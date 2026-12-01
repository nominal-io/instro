use std::collections::HashMap;
use std::collections::HashSet;
use std::sync::Arc;
use std::sync::Mutex;
use std::time::Duration;

use async_channel::Receiver;
use async_channel::Sender;
use futures_util::FutureExt;
use futures_util::StreamExt;
use opcua::client::MonitoredItem;
use opcua::client::SubscriptionCallbacks;
use opcua::types as ua;
use pyo3::exceptions::PyBaseException;
use pyo3::exceptions::PyRuntimeError;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use tokio::task::JoinHandle;
use tokio::time::Instant;
use tokio::time::MissedTickBehavior;
use tokio::time::interval;

use crate::client::OpcUaClient;
use crate::client::shutdown_result;
use crate::config::normalize_millis;
use crate::config::validate_interval;
use crate::error;
use crate::node::MAX_AGE_FRESH_MS;
use crate::node::Node;
use crate::node::NodeInput;
use crate::node::attribute_id;
use crate::util;
use crate::values::PyAttributeValue;

pyo3::import_exception!(builtins, ExceptionGroup);

const NOTIFICATION_BATCH_SIZE: usize = 64;

type Sample = (usize, ua::DataValue);

enum SetupOutcome {
    Ready(Subscription),
    Rejected(Vec<(Node, ua::StatusCode)>),
}

/// Iterate over ``(Node, AttributeValue)`` pairs from a subscription.
///
/// Set ``poll_interval_ms`` to read the selected attribute from nodes that sent
/// no notification during the interval. Samples accumulate while Python is idle.
///
/// Poll results wait until the next interval or a matching notification. If either
/// comparable timestamp shows the poll is strictly older, the poll is delivered
/// first. Otherwise, the notification replaces it. Unmatched polls are retained.
///
/// After ``close()``, you can still iterate over retained samples. A terminal
/// native error follows those samples once. A deletion error raises in ``close()``.
///
/// Examples:
///     >>> with client.subscribe(["/Objects/Server/ServerStatus/CurrentTime"]) as samples:
///     ...     node, value = next(samples)
///     ...     print(node.node_id, value.value)
#[pyclass(frozen, module = "instro.unstable._opcua")]
pub(crate) struct Subscription {
    nodes: Arc<Vec<Node>>,
    attribute: ua::AttributeId,
    ingress: Sender<Result<Sample, ua::StatusCode>>,
    samples: Receiver<PyResult<Sample>>,
    task: Mutex<Option<JoinHandle<PyResult<()>>>>,
}

#[pymethods]
impl Subscription {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __enter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    /// Return the next retained Node and selected attribute value.
    ///
    /// Waiting releases the GIL. While idle, the wait checks Python signals
    /// every 50 milliseconds. If interrupted, the subscription keeps producing
    /// samples and you can resume iteration with ``next()``.
    fn __next__(&self, py: Python<'_>) -> PyResult<Option<(Node, PyAttributeValue)>> {
        let received = util::wait_cancellable(py, async { Ok(self.samples.recv().await) })?;

        let sample = match received.ok() {
            None => return Ok(None),
            Some(value) => value?,
        };

        let (index, value) = sample;
        let node = self.nodes.get(index).ok_or_else(|| {
            error::status(
                ua::StatusCode::BadUnknownResponse,
                "notification referenced an unknown Node",
            )
        })?;

        let value = PyAttributeValue::from_native(py, self.attribute, value);
        Ok(Some((node.clone(), value)))
    }

    /// Stop monitoring the nodes and finish cleanup.
    ///
    /// Cleanup stops accepting notifications, finishes any admitted read, and
    /// retains accepted notifications and pending poll results for iteration.
    /// The caller that takes ownership of cleanup waits with the GIL released and
    /// defers Python signals. Concurrent callers can return before cleanup finishes.
    /// Cleanup succeeds if the session has disconnected or the server reports
    /// that the subscription is already absent.
    ///
    /// Raises:
    ///     OpcUaError: The client could not delete the subscription on the server.
    fn close(&self, py: Python<'_>) -> PyResult<()> {
        util::wait(py, async {
            self.ingress.close();
            let task = self
                .task
                .lock()
                .unwrap_or_else(|error| error.into_inner())
                .take();

            let Some(task) = task else {
                return Ok(());
            };

            task.await
                .map_err(|error| PyRuntimeError::new_err(error.to_string()))?
        })
    }

    /// Close on context exit, keeping a body exception primary.
    ///
    /// A cleanup failure is attached as the body's exception context. Without a
    /// body exception, the cleanup failure is raised directly.
    fn __exit__(
        &self,
        py: Python<'_>,
        _kind: &Bound<'_, PyAny>,
        value: Option<&Bound<'_, PyBaseException>>,
        _traceback: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        match (value, self.close(py)) {
            (Some(body), Err(cleanup)) => {
                PyErr::from_value(body.clone().into_any()).set_context(py, Some(cleanup));
                Ok(())
            }

            (_, result) => result,
        }
    }
}

impl Drop for Subscription {
    fn drop(&mut self) {
        // Dropping a Tokio JoinHandle detaches; the task retains the client until cleanup ends.
        self.ingress.close();
    }
}

#[pymethods]
impl OpcUaClient {
    /// Monitor one attribute across a group of nodes.
    ///
    /// If Python interrupts setup after allocation starts, native setup runs to
    /// completion and any resulting subscription is closed in the background.
    ///
    /// Args:
    ///     nodes (Iterable[Node | RelativePath | str]): Consumed once before native
    ///         allocation. Paths are rooted at RootFolder; duplicate or foreign
    ///         Nodes are rejected. Results retain these rooted Nodes.
    ///     publishing_interval_ms (float): Requested publishing interval in milliseconds.
    ///         Values at or below zero request the fastest supported publishing interval.
    ///         The server request uses whole milliseconds.
    ///     attribute (AttributeId | int | str | None): Group attribute, default Value.
    ///     lifetime_count (int): Requested subscription lifetime count, default 60.
    ///     max_keep_alive_count (int): Requested keep-alive count, default 20.
    ///     max_notifications_per_publish (int): Zero means no requested limit.
    ///     priority (int): Native unsigned byte priority, default zero.
    ///     publishing_enabled (bool): Enable native publishing, default True.
    ///     sampling_interval_ms (float): Milliseconds. Negative values (default -1) inherit
    ///         the publishing interval. Zero requests the fastest practical sampling.
    ///     queue_size (int): Native monitored-item queue request, default zero.
    ///     discard_oldest (bool): Native monitored-item discard policy, default False.
    ///     poll_interval_ms (float | None): Positive fallback polling period in
    ///         milliseconds. Defaults to 2000 ms. None disables fallback reads.
    ///
    /// Returns:
    ///     Subscription: Iterator over retained Node and AttributeValue pairs.
    ///
    /// Raises:
    ///     ValueError: A value, Node group, or resolved duplicate is invalid.
    ///     TypeError: A keyword or iterable element has an unsupported type.
    ///     OverflowError: An integer is outside the range of its subscription setting.
    ///     ExceptionGroup: Monitored-item rejections in request order, each carrying
    ///         the Node identifier and original status. Setup is rolled back first.
    ///     OpcUaError: A native setup service fails. Cleanup cannot hide this error.
    #[pyo3(name = "subscribe", signature = (
        nodes,
        publishing_interval_ms,
        *,
        attribute = None,
        lifetime_count = 60,
        max_keep_alive_count = 20,
        max_notifications_per_publish = 0,
        priority = 0,
        publishing_enabled = true,
        sampling_interval_ms = -1.0,
        queue_size = 0,
        discard_oldest = false,
        poll_interval_ms = 2000.,
    ))]
    fn subscribe_py(
        &self,
        py: Python<'_>,
        nodes: &Bound<'_, PyAny>,
        publishing_interval_ms: f64,
        attribute: Option<&Bound<'_, PyAny>>,
        lifetime_count: u32,
        max_keep_alive_count: u32,
        max_notifications_per_publish: u32,
        priority: u8,
        publishing_enabled: bool,
        sampling_interval_ms: f64,
        queue_size: u32,
        discard_oldest: bool,
        poll_interval_ms: Option<f64>,
    ) -> PyResult<Subscription> {
        // publish interval <= 0 means fastest publish frequency
        let publishing_interval = if publishing_interval_ms > 0. {
            normalize_millis(publishing_interval_ms)?
        } else if !publishing_interval_ms.is_finite() {
            return Err(PyValueError::new_err("publishing interval must be finite"));
        } else {
            Duration::ZERO
        };

        // sample interval < 0 means inherit the publish interval, == 0 means fastest sampling frequency
        let sampling_interval = if sampling_interval_ms > 0. {
            validate_interval(sampling_interval_ms)?
        } else if !sampling_interval_ms.is_finite() {
            return Err(PyValueError::new_err("sampling interval must be finite"));
        } else {
            sampling_interval_ms
        };

        let poll_interval = poll_interval_ms.map(normalize_millis).transpose()?;

        if let Some(period) = poll_interval {
            if period.is_zero() {
                return Err(PyValueError::new_err(
                    "background poll interval must be positive",
                ));
            }

            if Instant::now().checked_add(period).is_none() {
                return Err(PyValueError::new_err(
                    "poll interval exceeds the native clock range",
                ));
            }
        }

        let inputs = NodeInput::materialize(self, nodes)?;
        if inputs.is_empty() {
            return Err(PyValueError::new_err(
                "subscription requires at least one Node",
            ));
        }

        let attribute = attribute
            .map(attribute_id)
            .transpose()?
            .unwrap_or(ua::AttributeId::Value);

        let paths = inputs
            .iter()
            .filter_map(|input| match input {
                NodeInput::Node(_) => None,
                NodeInput::Path(path) => Some(path.clone()),
            })
            .collect::<Vec<_>>();

        let mut translated = if paths.is_empty() {
            Vec::new()
        } else {
            util::wait_cancellable(py, self.translate(paths))?
        }
        .into_iter();

        let mut nodes = Vec::with_capacity(inputs.len());
        let mut requests = Vec::with_capacity(inputs.len());
        let mut unique = HashSet::new();

        for (index, input) in inputs.into_iter().enumerate() {
            let node = match input {
                NodeInput::Node(node) => node,
                NodeInput::Path(_) => translated.next().ok_or_else(|| {
                    error::status(
                        ua::StatusCode::BadUnexpectedError,
                        "missing translated Node",
                    )
                })?,
            };

            let node_id = node.node_id();

            if !unique.insert(node_id.clone()) {
                return Err(PyValueError::new_err(format!(
                    "duplicate node: '{node_id}'"
                )));
            }

            let handle = u32::try_from(index + 1)
                .map_err(|_| PyValueError::new_err("too many monitored Nodes"))?;

            let parameters = ua::MonitoringParameters {
                client_handle: handle,
                sampling_interval,
                queue_size,
                discard_oldest,
                ..Default::default()
            };

            requests.push(ua::MonitoredItemCreateRequest {
                item_to_monitor: ua::ReadValueId::new(node_id.clone(), attribute),
                monitoring_mode: ua::MonitoringMode::Reporting,
                requested_parameters: parameters,
            });

            nodes.push(node);
        }

        let client = self.clone();
        let outcome = util::wait_detached(py, async move {
            client
                .subscribe(
                    nodes,
                    requests,
                    attribute,
                    publishing_interval,
                    lifetime_count,
                    max_keep_alive_count,
                    max_notifications_per_publish,
                    priority,
                    publishing_enabled,
                    poll_interval,
                )
                .await
        })?;

        match outcome {
            SetupOutcome::Ready(subscription) => Ok(subscription),
            SetupOutcome::Rejected(rejections) => {
                Err(monitored_item_exception_group(py, rejections)?)
            }
        }
    }
}

impl OpcUaClient {
    async fn subscribe(
        &self,
        nodes: Vec<Node>,
        requests: Vec<ua::MonitoredItemCreateRequest>,
        attribute: ua::AttributeId,
        publishing_interval: Duration,
        lifetime_count: u32,
        max_keep_alive_count: u32,
        max_notifications_per_publish: u32,
        priority: u8,
        publishing_enabled: bool,
        poll_interval: Option<Duration>,
    ) -> PyResult<SetupOutcome> {
        let (ingress, notifications) = async_channel::unbounded();
        let callback_ingress = ingress.clone();
        let status_ingress = ingress.clone();

        let on_status_change = move |notification: ua::StatusChangeNotification| {
            if notification.status.is_bad() {
                let _ = status_ingress.try_send(Err(notification.status));
            }
        };

        let on_data_value = move |value, item: &MonitoredItem| {
            let index = item.client_handle() as usize - 1;
            let _ = callback_ingress.try_send(Ok((index, value)));
        };

        let callback =
            SubscriptionCallbacks::new(on_status_change, on_data_value, |_event, _item| {});

        self.with_session(async |session| {
            let id = session
                .create_subscription(
                    publishing_interval,
                    lifetime_count,
                    max_keep_alive_count,
                    max_notifications_per_publish,
                    priority,
                    publishing_enabled,
                    callback,
                )
                .await
                .map_err(error::native)?;

            let monitored_items = session
                .create_monitored_items(id, ua::TimestampsToReturn::Both, requests)
                .await;

            let rejections = monitored_items.map_err(error::native).and_then(|results| {
                if results.len() != nodes.len() {
                    return Err(error::status(
                        ua::StatusCode::BadUnexpectedError,
                        "monitored-item result count does not match the requested Nodes",
                    ));
                }

                let rejections = nodes
                    .iter()
                    .zip(results)
                    .filter_map(|(node, item)| {
                        let status = item.result.status_code;
                        (!status.is_good()).then(|| (node.clone(), status))
                    })
                    .collect::<Vec<_>>();

                Ok(rejections)
            });

            match rejections {
                Ok(rejections) if rejections.is_empty() => {}

                outcome => {
                    ingress.close();
                    let _ = session.delete_subscription(id).await;
                    return outcome.map(SetupOutcome::Rejected);
                }
            }

            let nodes = Arc::new(nodes);
            let (output, samples) = async_channel::unbounded();

            let task = tokio::spawn(subscription_loop(
                self.clone(),
                nodes.clone(),
                attribute,
                id,
                notifications,
                output,
                poll_interval,
            ));

            Ok(SetupOutcome::Ready(Subscription {
                nodes,
                attribute,
                ingress,
                samples,
                task: Mutex::new(Some(task)),
            }))
        })
        .await
    }
}

fn monitored_item_exception_group(
    py: Python<'_>,
    rejections: Vec<(Node, ua::StatusCode)>,
) -> PyResult<PyErr> {
    let mut errors = Vec::with_capacity(rejections.len());

    for (node, status) in rejections {
        let failure = error::status(
            status,
            format!("monitoring Node {}: {status}", node.node_id()),
        );

        failure.value(py).setattr("node", node)?;
        errors.push(failure.into_value(py));
    }

    Ok(ExceptionGroup::new_err((
        "monitored-item setup failed",
        errors,
    )))
}

/// Run the original quiet-membership and one-interval reconciliation policy.
///
/// The only policy collections are the quiet indices and one pending poll per
/// Node. Native reads stay inline: notifications accepted during a read wait for
/// it to finish, and a Python interruption cannot abandon its Session guard.
/// Channel closure disables future reads and drains through the same merge path.
async fn subscription_loop(
    client: OpcUaClient,
    nodes: Arc<Vec<Node>>,
    attribute: ua::AttributeId,
    id: u32,
    notifications: Receiver<Result<Sample, ua::StatusCode>>,
    output: Sender<PyResult<Sample>>,
    poll_interval: Option<Duration>,
) -> PyResult<()> {
    let mut timer = match poll_interval {
        None => None,

        Some(period) => {
            let mut timer = interval(period);
            timer.set_missed_tick_behavior(MissedTickBehavior::Skip);

            // Consume Tokio's immediate tick so polling starts after a full period.
            timer.tick().await;
            Some(timer)
        }
    };

    let mut quiet = (0..nodes.len()).collect::<HashSet<_>>();
    let mut pending = HashMap::<usize, ua::DataValue>::new();
    let mut terminal = None;
    let mut shutdown = client.shutdown();

    let chunks = notifications.clone().ready_chunks(NOTIFICATION_BATCH_SIZE);
    tokio::pin!(chunks);

    loop {
        let tick = async {
            match timer.as_mut() {
                None => std::future::pending().await,

                Some(timer) => {
                    timer.tick().await;
                }
            }
        };

        let (poll_due, chunk) = tokio::select! {
            biased;
            _ = shutdown.changed(), if !notifications.is_closed() => {
                terminal = shutdown.borrow().as_ref().and_then(|result| shutdown_result(result).err());
                notifications.close();
                continue;
            }

            _ = tick, if !notifications.is_closed() => {
                flush_pending(&output, &mut pending);

                // Give queued notifications a turn before starting another read.
                (true, chunks.next().now_or_never().flatten().unwrap_or_default())
            }

            chunk = chunks.next() => {
                let Some(chunk) = chunk else {
                    break;
                };
                (false, chunk)
            }
        };

        for notification in chunk {
            let (index, value) = match notification {
                Ok(sample) => sample,

                Err(status) => {
                    terminal
                        .get_or_insert_with(|| error::status(status, "native subscription ended"));

                    notifications.close();
                    continue;
                }
            };

            quiet.remove(&index);

            if let Some(polled) = pending.remove(&index)
                && polled_is_older(&polled, &value)
            {
                emit(&output, Ok((index, polled)));
            }

            emit(&output, Ok((index, value)));
        }

        if !poll_due || notifications.is_closed() {
            continue;
        }

        if !quiet.is_empty() {
            let indices = quiet.iter().copied().collect::<Vec<_>>();

            let requests = indices
                .iter()
                .filter_map(|index| nodes.get(*index))
                .map(|node| ua::ReadValueId::new(node.node_id().clone(), attribute))
                .collect::<Vec<_>>();

            let read = client
                .with_session(async |session| {
                    // This is the read's admission point, under the Session read guard.
                    // A close before admission skips it; an admitted read always completes.
                    if notifications.is_closed() {
                        return Ok(None);
                    }

                    let read = session
                        .read(&requests, ua::TimestampsToReturn::Both, MAX_AGE_FRESH_MS)
                        .await;

                    Ok(Some(read))
                })
                .await;

            match read {
                Ok(None) => continue,

                Err(_) => {
                    notifications.close();
                    continue;
                }

                Ok(Some(Ok(values))) if values.len() == indices.len() => {
                    pending.extend(indices.into_iter().zip(values));
                }

                other => {
                    tracing::warn!(result = ?other, "fallback subscription read failed");
                }
            }
        }

        quiet = (0..nodes.len()).collect();
    }

    flush_pending(&output, &mut pending);

    let terminal = terminal.or_else(|| {
        shutdown
            .borrow()
            .as_ref()
            .and_then(|result| shutdown_result(result).err())
    });
    if let Some(error) = terminal {
        emit(&output, Err(error));
    }

    drop(output);

    // The outer Result describes admission only; the inner Result is actual deletion.
    // A missing or terminal Session admits no deletion.
    let deletion = client
        .with_session(async |session| {
            Ok(session.delete_subscription(id).await.map_err(error::native))
        })
        .await;

    match deletion {
        Err(_) | Ok(Ok(ua::StatusCode::BadSubscriptionIdInvalid)) => Ok(()),
        Ok(Err(error)) => Err(error),
        Ok(Ok(status)) if !status.is_good() => Err(error::status(status, "deleting subscription")),
        Ok(Ok(_)) => Ok(()),
    }
}

fn emit(output: &Sender<PyResult<Sample>>, result: PyResult<Sample>) {
    let _ = output.try_send(result);
}

fn flush_pending(output: &Sender<PyResult<Sample>>, pending: &mut HashMap<usize, ua::DataValue>) {
    for sample in pending.drain() {
        emit(output, Ok(sample));
    }
}

fn polled_is_older(polled: &ua::DataValue, notification: &ua::DataValue) -> bool {
    let source = polled.source_timestamp.zip(notification.source_timestamp);
    let server = polled.server_timestamp.zip(notification.server_timestamp);

    source.is_some_and(|(poll, note)| {
        (poll, polled.source_picoseconds.unwrap_or(0))
            < (note, notification.source_picoseconds.unwrap_or(0))
    }) || server.is_some_and(|(poll, note)| {
        (poll, polled.server_picoseconds.unwrap_or(0))
            < (note, notification.server_picoseconds.unwrap_or(0))
    })
}

#[cfg(test)]
mod polling_freshness_tests {
    use super::*;

    #[test]
    fn either_comparable_clock_can_make_poll_strictly_older() {
        let timestamp = ua::DateTime::from(116_444_736_000_000_000);
        let sample = |source: Option<u16>, server: Option<u16>| ua::DataValue {
            source_timestamp: source.map(|_| timestamp),
            source_picoseconds: source,
            server_timestamp: server.map(|_| timestamp),
            server_picoseconds: server,
            ..Default::default()
        };

        let later_tick = ua::DataValue {
            source_timestamp: Some(ua::DateTime::from(116_444_736_000_000_001)),
            source_picoseconds: Some(0),
            ..Default::default()
        };

        let missing_fraction = ua::DataValue {
            source_timestamp: Some(timestamp),
            ..Default::default()
        };

        let cases = [
            (
                sample(Some(101), Some(900)),
                sample(Some(102), Some(800)),
                true,
            ),
            (
                sample(Some(900), Some(101)),
                sample(Some(800), Some(102)),
                true,
            ),
            (
                sample(Some(102), Some(102)),
                sample(Some(101), Some(101)),
                false,
            ),
            (sample(Some(101), None), sample(Some(101), None), false),
            (sample(None, Some(101)), sample(Some(102), None), false),
            (sample(Some(0), None), sample(None, None), false),
            (sample(Some(9000), None), later_tick, true),
            (missing_fraction, sample(Some(0), None), false),
        ];

        for (polled, notification, expected) in cases {
            assert_eq!(polled_is_older(&polled, &notification), expected);
        }
    }
}
