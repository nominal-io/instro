use std::path::PathBuf;
use std::sync::Arc;

use futures_util::StreamExt;
use opcua::client::ClientBuilder;
use opcua::client::ConnectionSource;
use opcua::client::Session;
use opcua::client::SessionDropGuard;
use opcua::client::SessionEventLoop;
use opcua::client::SessionPollResult;
use opcua::client::transport::TcpConnector;
use opcua::types as ua;
use pyo3::exceptions::PyBaseException;
use pyo3::exceptions::PyRuntimeError;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use tokio::sync::RwLock;
use tokio::sync::watch;

use crate::config::{self};
use crate::error;
use crate::util;
use crate::values::EndpointDescription;

struct DialUrl<'a>(&'a str);

impl<'a> ConnectionSource for DialUrl<'a> {
    type Builder = &'a str;

    fn get_connector(&self, _: &ua::EndpointDescription) -> Result<Self::Builder, ua::Error> {
        Ok(self.0)
    }
}

#[derive(Clone)]
pub(crate) enum ClientState {
    Recovering,
    Connected,
    Finished(Option<(ua::StatusCode, String)>),
}

impl ClientState {
    pub(crate) fn finished_result(&self) -> Option<PyResult<()>> {
        match self {
            Self::Finished(None) => Some(Ok(())),
            Self::Finished(Some((code, message))) => Some(Err(error::status(*code, message))),
            _ => None,
        }
    }
}

/// A shared synchronous OPC UA session, created with ``connect()``.
///
/// Nodes and subscriptions retain this client. Explicit disconnection affects
/// every handle; dropping the original Python variable alone does not.
/// Use a context manager to disconnect when leaving a scope.
///
/// Examples:
///     >>> from instro.unstable.opcua import OpcUaClient
///     >>> with OpcUaClient.connect("opc.tcp://localhost:4840") as client:
///     ...     print(client.objects.node_id)
#[pyclass(frozen, from_py_object, module = "instro.unstable._opcua")]
#[derive(Clone)]
pub(crate) struct OpcUaClient {
    session: Arc<RwLock<Option<SessionDropGuard>>>,
    state: watch::Receiver<ClientState>,
}

impl OpcUaClient {
    fn from_native(session: Arc<Session>, driver: SessionEventLoop<TcpConnector>) -> Self {
        let guard = session.close_on_drop();

        let (state_tx, state) = watch::channel(ClientState::Recovering);
        let progress = state_tx.clone();

        let event_loop_driver = tokio::spawn(async move {
            let events = driver.enter();
            tokio::pin!(events);

            while let Some(event) = events.next().await {
                match event {
                    Err(code) => return Err(code),

                    Ok(SessionPollResult::Reconnected(_mode)) => {
                        progress.send_replace(ClientState::Connected);
                    }

                    Ok(
                        SessionPollResult::BeginConnect
                        | SessionPollResult::ConnectionLost(_)
                        | SessionPollResult::ReconnectFailed(_),
                    ) => {
                        progress.send_replace(ClientState::Recovering);
                    }

                    _ => (),
                }
            }

            Ok(())
        });

        tokio::spawn(async move {
            let result = match event_loop_driver.await {
                Ok(result) => result.err().map(|s| {
                    (
                        s,
                        "native event loop ended with a failure status".to_string(),
                    )
                }),
                Err(e) => Some((ua::StatusCode::BadDisconnect, e.to_string())),
            };

            state_tx.send_replace(ClientState::Finished(result));
        });

        Self {
            session: Arc::new(RwLock::new(Some(guard))),
            state,
        }
    }

    async fn activate(self) -> PyResult<Self> {
        let mut state = self.state.clone();
        let state = state
            .wait_for(|state| matches!(state, ClientState::Connected | ClientState::Finished(_)))
            .await
            .map_err(|e| {
                PyRuntimeError::new_err(format!("native session supervisor ended: {}", e))
            })?;

        match state.clone() {
            ClientState::Connected => Ok(self),
            ClientState::Finished(Some((code, message))) => Err(error::status(code, message)),
            _ => Err(PyRuntimeError::new_err(
                "native session supervisor ended without a result",
            )),
        }
    }

    pub(crate) async fn with_session<T>(
        &self,
        operation: impl AsyncFnOnce(&Session) -> PyResult<T>,
    ) -> PyResult<T> {
        let guard = self.session.read().await;
        let session = guard.as_ref().ok_or_else(disconnected)?;

        if let Some(result) = self.state.borrow().finished_result() {
            result?;
            return Err(disconnected());
        }

        operation(session).await
    }

    #[expect(
        dead_code,
        reason = "client identity is checked by the Node API upstack"
    )]
    pub(crate) fn same_client(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.session, &other.session)
    }

    #[cfg_attr(
        not(test),
        expect(dead_code, reason = "subscription state is consumed upstack")
    )]
    pub(crate) fn native_state(&self) -> watch::Receiver<ClientState> {
        self.state.clone()
    }

    pub(crate) async fn disconnect_async(&self) -> PyResult<()> {
        let Some(session) = self.session.write().await.take() else {
            return Ok(());
        };

        let close = session.disconnect().await.map_err(error::native);
        drop(session);

        let mut state = self.state.clone();
        let shutdown = state
            .wait_for(|state| matches!(state, ClientState::Finished(_)))
            .await
            .map_err(|error| PyRuntimeError::new_err(error.to_string()))
            .and_then(|state| state.finished_result().unwrap_or(Ok(())));

        match shutdown {
            Err(shutdown) => {
                if let Err(close) = close {
                    Python::attach(|py| shutdown.set_context(py, Some(close)));
                }
                Err(shutdown)
            }
            Ok(()) => close,
        }
    }
}

fn disconnected() -> PyErr {
    error::status(
        ua::StatusCode::BadServerNotConnected,
        "client is disconnected",
    )
}

#[pymethods]
impl OpcUaClient {
    /// Connect anonymously with the native default connection settings.
    ///
    /// Waiting releases the GIL. If Python interrupts the wait, cleanup starts
    /// in the background.
    ///
    /// Args:
    ///     endpoint_url (str): OPC UA server endpoint URL.
    ///
    /// Returns:
    ///     OpcUaClient: An activated shared client.
    ///
    /// Raises:
    ///     KeyboardInterrupt: Python interrupts the connection wait.
    #[staticmethod]
    #[pyo3(signature = (endpoint_url))]
    fn connect(py: Python<'_>, endpoint_url: String) -> PyResult<Self> {
        let mut builder = ClientBuilder::new()
            .application_name(config::APPLICATION_NAME)
            .application_uri(config::APPLICATION_URI);

        if let Some(path) = config::pki_dir() {
            builder = builder.pki_dir(path);
        }

        let factory = builder
            .client()
            .map_err(|errors| PyValueError::new_err(errors.join("; ")))?;

        let endpoint = ua::EndpointDescription {
            endpoint_url: endpoint_url.as_str().into(),
            security_policy_uri: opcua::crypto::SecurityPolicy::None.to_uri().into(),
            security_mode: ua::MessageSecurityMode::None,
            ..Default::default()
        };

        // Endpoint negotiation supplies the session and driver; only the driver's
        // Connected state establishes that the client is ready to return.
        let (session, driver) = util::wait_cancellable(py, async {
            let endpoints = factory
                .get_server_endpoints_from_url(endpoint_url.as_str())
                .await
                .map_err(error::native)?;

            factory
                .session_builder()
                .with_endpoints(endpoints)
                .connect_to_matching_endpoint(endpoint)
                .map_err(error::native)?
                .with_connector(DialUrl(&endpoint_url))
                .build(factory.certificate_store().clone())
                .map_err(error::native)
        })?;

        util::wait_cancellable(py, async {
            Self::from_native(session, driver).activate().await
        })
    }

    /// Disconnect the shared OPC UA session.
    ///
    /// Admitted operations finish first. The caller that takes the session waits
    /// for shutdown with the GIL released and defers Python signals. A concurrent
    /// caller can return before shutdown finishes. During recovery, the client can
    /// stop without sending a CloseSession request.
    ///
    /// Raises:
    ///     OpcUaError: Native shutdown reports a failure.
    fn disconnect(&self, py: Python<'_>) -> PyResult<()> {
        let client = self.clone();

        let disconnect = async move { client.disconnect_async().await };

        util::wait(py, util::run_detached(disconnect))
    }

    /// Enable native reconnect attempts for the existing session.
    ///
    /// This does not restart a native event loop that has already finished.
    fn enable_reconnects(&self, py: Python<'_>) -> PyResult<()> {
        let client = self.clone();

        let enable = async move {
            client
                .with_session(async |session| {
                    session.enable_reconnects();
                    Ok(())
                })
                .await
        };

        util::wait_detached(py, enable)
    }

    /// Disable native reconnect attempts for the existing session.
    fn disable_reconnects(&self, py: Python<'_>) -> PyResult<()> {
        let client = self.clone();

        let disable = async move {
            client
                .with_session(async |session| {
                    session.disable_reconnects();
                    Ok(())
                })
                .await
        };

        util::wait_detached(py, disable)
    }

    fn __enter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __exit__(
        &self,
        py: Python<'_>,
        _kind: &Bound<'_, PyAny>,
        value: Option<&Bound<'_, PyBaseException>>,
        _traceback: &Bound<'_, PyAny>,
    ) -> PyResult<()> {
        match (value, self.disconnect(py)) {
            (Some(body), Err(cleanup)) => {
                PyErr::from_value(body.clone().into_any()).set_context(py, Some(cleanup));
                Ok(())
            }

            (_, result) => result,
        }
    }
}

/// Discover endpoint security, identity, and application metadata.
///
/// The discovery wait releases the GIL and can be interrupted by Python signals.
///
/// Args:
///     endpoint_url (str): OPC UA discovery endpoint URL.
///     pki_dir (str | os.PathLike[str] | None): Certificate store directory.
///         Defaults to the same location as ``OpcUaClient.connect()``.
///
/// Returns:
///     list[EndpointDescription]: Endpoints reported by the server, in response order.
///
/// Raises:
///     OpcUaError: Native endpoint discovery fails.
///     KeyboardInterrupt: Python interrupts the discovery wait.
#[pyfunction(signature = (endpoint_url, *, pki_dir = None))]
fn get_endpoints(
    py: Python<'_>,
    endpoint_url: String,
    pki_dir: Option<PathBuf>,
) -> PyResult<Vec<EndpointDescription>> {
    util::wait_cancellable(py, async {
        let mut builder = ClientBuilder::new()
            .application_name(config::APPLICATION_NAME)
            .application_uri(config::APPLICATION_URI)
            .session_retry_limit(0);

        if let Some(path) = pki_dir.or_else(config::pki_dir) {
            builder = builder.pki_dir(path);
        }

        builder
            .client()
            .map_err(|errors| PyValueError::new_err(errors.join("; ")))?
            .get_server_endpoints_from_url(endpoint_url)
            .await
            .map(|values| values.into_iter().map(EndpointDescription::from).collect())
            .map_err(error::native)
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<OpcUaClient>()?;
    module.add_function(wrap_pyfunction!(get_endpoints, module)?)
}

#[cfg(test)]
pub(crate) mod lifecycle_tests {
    use std::path::Path;
    use std::time::Duration;

    use futures_util::poll;
    use instro_opcua_test::TestServer;
    use tokio::sync::oneshot;

    use super::*;

    pub(crate) fn failure_status<T>(result: PyResult<T>) -> ua::StatusCode {
        let error = result.err().expect("operation unexpectedly succeeded");
        Python::attach(|py| {
            let value = error
                .value(py)
                .getattr("status_code")
                .expect("missing status code");

            *value
                .extract::<crate::values::StatusCode>()
                .expect("invalid status code")
                .as_ref()
        })
    }

    pub(crate) async fn native_client(server: &TestServer, pki: &Path) -> OpcUaClient {
        Python::initialize();
        let certificates = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/opcua/certs");
        let mut factory = ClientBuilder::new()
            .application_name("Rust lifecycle test")
            .application_uri("urn:nominal:instro-opcua-client")
            .pki_dir(pki)
            .certificate_path(certificates.join("client-cert.pem"))
            .private_key_path(certificates.join("client-key.pem"))
            .create_sample_keypair(false)
            .trust_server_certs(true)
            .verify_server_certs(false)
            .session_retry_limit(-1)
            .session_retry_initial(Duration::from_millis(1))
            .session_retry_max(Duration::from_millis(10))
            .client()
            .expect("native client configuration");

        let endpoint = ua::EndpointDescription {
            endpoint_url: server.endpoint_url().into(),
            security_policy_uri: opcua::crypto::SecurityPolicy::None.to_uri().into(),
            security_mode: ua::MessageSecurityMode::None,
            ..Default::default()
        };

        let (session, driver) = factory
            .connect_to_matching_endpoint(endpoint, opcua::client::IdentityToken::Anonymous)
            .await
            .expect("native endpoint discovery");

        OpcUaClient::from_native(session, driver)
    }

    #[tokio::test]
    async fn disconnect_drains_admitted_work_and_first_caller_owns_native_completion()
    -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let mut client = native_client(&server, pki.path()).await;
        let mut native_completion = client.native_state();
        let (completion, controlled) = watch::channel(ClientState::Recovering);
        client.state = controlled;
        let (release, gate) = oneshot::channel();
        let operation = client.with_session(async |_| {
            gate.await.expect("release operation");
            Ok(73)
        });

        tokio::pin!(operation);
        assert!(poll!(operation.as_mut()).is_pending());

        let disconnect = client.disconnect_async();
        tokio::pin!(disconnect);
        assert!(poll!(disconnect.as_mut()).is_pending());

        let late = client.with_session(async |_| Ok(91));
        tokio::pin!(late);
        assert!(poll!(late.as_mut()).is_pending());

        release.send(()).expect("operation still waiting");
        assert_eq!(operation.await?, 73);
        assert!(poll!(disconnect.as_mut()).is_pending());
        assert_eq!(
            failure_status(late.await),
            ua::StatusCode::BadServerNotConnected
        );

        client.disconnect_async().await?;
        native_completion
            .wait_for(|state| matches!(state, ClientState::Finished(..)))
            .await
            .expect("native session supervisor ended");
        assert!(poll!(disconnect.as_mut()).is_pending());

        completion.send_replace(ClientState::Finished(Some((
            ua::StatusCode::BadTimeout,
            "test".to_string(),
        ))));
        assert_eq!(failure_status(disconnect.await), ua::StatusCode::BadTimeout);
        Ok(())
    }

    #[tokio::test]
    async fn disconnect_during_real_recovery_finishes_native_loop() -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let client = native_client(&server, pki.path()).await;
        let mut state = client.native_state();
        tokio::time::timeout(Duration::from_secs(5), async {
            while !matches!(*state.borrow_and_update(), ClientState::Connected) {
                state.changed().await.expect("native connection progress");
            }

            drop(server);
            while !matches!(*state.borrow_and_update(), ClientState::Recovering) {
                state.changed().await.expect("native recovery progress");
            }

            client.disconnect_async().await?;
            assert!(matches!(*state.borrow(), ClientState::Finished(_)));
            Ok(())
        })
        .await
        .expect("native recovery and disconnection complete")
    }

    #[tokio::test]
    async fn successful_activation_reports_connected() -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let client = native_client(&server, pki.path()).await;
        let state = client.native_state();

        let _client = client.activate().await?;
        assert!(matches!(*state.borrow(), ClientState::Connected));

        Ok(())
    }

    #[tokio::test]
    async fn last_owner_drop_finishes_native_loop() -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let client = native_client(&server, pki.path()).await;
        let mut state = client.native_state();
        while !matches!(*state.borrow_and_update(), ClientState::Connected) {
            state.changed().await.expect("native connection progress");
        }

        drop(client);
        state
            .wait_for(|state| matches!(state, ClientState::Finished(..)))
            .await
            .expect("native session supervisor ended");

        Ok(())
    }
}
