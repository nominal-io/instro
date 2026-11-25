use std::future::ready;
use std::path::PathBuf;
use std::sync::Arc;
use std::time::Instant;

use futures_util::TryStreamExt;
use opcua::client::ClientBuilder;
use opcua::client::ConnectionSource;
use opcua::client::Session;
use opcua::client::SessionDropGuard;
use opcua::client::SessionEventLoop;
use opcua::client::SessionPollResult;
use opcua::client::transport::TcpConnector;
use opcua::crypto::SecurityPolicy;
use opcua::types as ua;
use pyo3::exceptions::PyBaseException;
use pyo3::exceptions::PyRuntimeError;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use tokio::sync::RwLock;
use tokio::sync::watch;

use crate::config;
use crate::config::IdentityToken;
use crate::config::normalize_millis;
use crate::config::normalize_secs;
use crate::error;
use crate::util;
use crate::values::EndpointDescription;

struct DialUrl<'a> {
    url: &'a str,
    require_encrypted_password: bool,
}

impl<'a> ConnectionSource for DialUrl<'a> {
    type Builder = &'a str;

    fn get_connector(
        &self,
        endpoint: &ua::EndpointDescription,
    ) -> Result<Self::Builder, ua::Error> {
        if !self.require_encrypted_password {
            return Ok(self.url);
        }

        let channel_policy = SecurityPolicy::from_uri(endpoint.security_policy_uri.as_ref());
        let channel_policy_encrypts = !matches!(
            channel_policy,
            SecurityPolicy::None | SecurityPolicy::Unknown
        );

        if endpoint.security_mode == ua::MessageSecurityMode::SignAndEncrypt
            && channel_policy_encrypts
        {
            return Ok(self.url);
        }

        let token_encrypts = endpoint
            .find_policy(ua::UserTokenType::UserName)
            .is_some_and(|token| {
                if token.security_policy_uri.is_empty() {
                    return endpoint.security_mode == ua::MessageSecurityMode::Sign
                        && channel_policy_encrypts;
                }

                let policy = SecurityPolicy::from_uri(token.security_policy_uri.as_ref());
                !matches!(policy, SecurityPolicy::None | SecurityPolicy::Unknown)
            });

        if token_encrypts {
            return Ok(self.url);
        }

        Err(ua::Error::new(
            ua::StatusCode::BadSecurityPolicyRejected,
            "Refusing to send a plaintext OPC UA password without allow_plaintext_creds=True",
        ))
    }
}

pub(crate) type ShutdownResult = Result<(), (ua::StatusCode, String)>;

pub(crate) fn shutdown_result(result: &ShutdownResult) -> PyResult<()> {
    result
        .as_ref()
        .copied()
        .map_err(|(code, message)| error::status(*code, message))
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
    shutdown: watch::Receiver<Option<ShutdownResult>>,
}

impl OpcUaClient {
    fn from_native(session: Arc<Session>, driver: SessionEventLoop<TcpConnector>) -> Self {
        let guard = session.close_on_drop();

        let (shutdown_tx, shutdown) = watch::channel(None);

        let event_loop_driver = tokio::spawn(async move {
            driver
                .enter()
                .try_for_each(|event| {
                    if matches!(event, SessionPollResult::Reconnected(_))
                        && session.subscription_state().lock().len() > 0
                    {
                        session.trigger_publish_now();
                    }

                    ready(Ok(()))
                })
                .await
        });

        tokio::spawn(async move {
            let result = match event_loop_driver.await {
                Ok(result) => result.map_err(|status| {
                    (
                        status,
                        "native event loop ended with a failure status".to_string(),
                    )
                }),
                Err(e) => Err((ua::StatusCode::BadDisconnect, e.to_string())),
            };

            shutdown_tx.send_replace(Some(result));
        });

        Self {
            session: Arc::new(RwLock::new(Some(guard))),
            shutdown,
        }
    }

    async fn activate(self) -> PyResult<Self> {
        let connected = self
            .session
            .read()
            .await
            .as_ref()
            .ok_or_else(disconnected)?
            .wait_for_connection()
            .await;

        if connected && self.shutdown.borrow().is_none() {
            return Ok(self);
        }

        self.wait_for_shutdown().await.map_err(|error| {
            PyRuntimeError::new_err(format!("native session supervisor ended: {error}"))
        })??;

        Err(PyRuntimeError::new_err(
            "native session supervisor ended without a result",
        ))
    }

    pub(crate) async fn with_session<T>(
        &self,
        operation: impl AsyncFnOnce(&Session) -> PyResult<T>,
    ) -> PyResult<T> {
        let guard = self.session.read().await;
        let session = guard.as_ref().ok_or_else(disconnected)?;

        if let Some(result) = self.shutdown.borrow().as_ref() {
            shutdown_result(result)?;
            return Err(disconnected());
        }

        operation(session).await
    }

    pub(crate) fn same_client(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.session, &other.session)
    }

    pub(crate) fn shutdown(&self) -> watch::Receiver<Option<ShutdownResult>> {
        self.shutdown.clone()
    }

    async fn wait_for_shutdown(&self) -> Result<PyResult<()>, watch::error::RecvError> {
        let mut shutdown = self.shutdown();
        let result = shutdown.wait_for(Option::is_some).await?;
        Ok(result.as_ref().map_or(Ok(()), shutdown_result))
    }

    pub(crate) async fn disconnect_async(&self) -> PyResult<()> {
        let Some(session) = self.session.write().await.take() else {
            return Ok(());
        };

        let close = session.disconnect().await.map_err(error::native);
        drop(session);

        let shutdown = self
            .wait_for_shutdown()
            .await
            .map_err(|error| PyRuntimeError::new_err(error.to_string()))
            .and_then(|result| result);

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
    /// Connect to an endpoint using native OPC UA connection and retry settings.
    ///
    /// Duration parameters accept finite nonnegative numbers in the units named
    /// by each parameter. Passing None for an optional override uses the native
    /// default. All settings after ``endpoint_url`` are keyword-only.
    ///
    /// Waiting releases the GIL. If Python interrupts the wait, cleanup starts
    /// in the background.
    ///
    /// Args:
    ///     endpoint_url (str): OPC UA server endpoint URL.
    ///     identity (IdentityToken | None): User identity; ``None`` is anonymous.
    ///     security_policy (SecurityPolicy | str): Policy value, canonical name,
    ///         supported AES alias, or full policy URI. Defaults to ``None`` policy.
    ///     security_mode (MessageSecurityMode | str): ``None``, ``Sign``, or
    ///         ``SignAndEncrypt``; names are case-insensitive. Defaults to ``None`` mode.
    ///     application_name (str): Application display name. Defaults to
    ///         ``Nominal OPC UA Client``.
    ///     application_uri (str): Application URI. Defaults to ``urn:nominal:opcua-client``.
    ///     product_uri (str): Product URI. Defaults to an empty string.
    ///     create_sample_keypair (bool): Generate a sample application key pair
    ///         when native provisioning requires it. Defaults to ``False``.
    ///     certificate_path (str | os.PathLike[str] | None): Application certificate
    ///         path relative to the PKI directory; supply with ``private_key_path``. Defaults to ``None``.
    ///     private_key_path (str | os.PathLike[str] | None): Application private key
    ///         path relative to the PKI directory; supply with ``certificate_path``. Defaults to ``None``.
    ///     trust_server_certs (bool): Automatically place server certificates in the
    ///         native trusted store. Defaults to ``False``.
    ///     verify_server_certs (bool): Verify hostname, application URI, and validity dates.
    ///         Trust and key-length checks still apply when false. Defaults to ``True``.
    ///     pki_dir (str | os.PathLike[str] | None): Native PKI directory.
    ///         Defaults to the native PKI location when omitted.
    ///     preferred_locales (list[str] | None): Preferred locale IDs, in order.
    ///     channel_lifetime (int | None): Requested secure channel lifetime in milliseconds.
    ///     session_retry_limit (int | None): Native retry limit: ``-1`` for unlimited,
    ///         ``0`` for none, or a positive count.
    ///     session_retry_initial_s (float | None): Initial reconnect backoff in seconds.
    ///     session_retry_max_s (float | None): Maximum reconnect backoff in seconds.
    ///     keep_alive_interval_s (float | None): Session keep-alive interval in seconds.
    ///     max_array_length (int | None): Maximum decoded array length. Zero permits no elements.
    ///     max_byte_string_length (int | None): Maximum decoded byte-string length in bytes.
    ///         Zero permits no bytes.
    ///     max_chunk_count (int | None): Maximum chunks per message. Zero means unlimited.
    ///     max_chunk_size (int | None): Maximum outgoing chunk size in bytes.
    ///     max_incoming_chunk_size (int | None): Maximum incoming chunk size in bytes.
    ///     max_message_size (int | None): Maximum outgoing message size in bytes.
    ///         Zero means unlimited.
    ///     max_string_length (int | None): Maximum decoded string size in bytes.
    ///         Zero permits no string content.
    ///     max_failed_keep_alive_count (int | None): Failed keep-alive limit before native closure.
    ///         Zero disables this limit.
    ///     request_timeout_s (float | None): Ordinary request timeout in seconds.
    ///     publish_timeout_s (float | None): Publish request timeout in seconds.
    ///     min_publish_interval_ms (float | None): Client minimum publish interval in
    ///         milliseconds.
    ///     ignore_clock_skew (bool): Ignore clock skew in native transport handling.
    ///         Defaults to ``False``.
    ///     recreate_monitored_items_chunk (int | None): Maximum monitored items per
    ///         restoration request.
    ///     recreate_subscriptions (bool): Let native recovery transfer or recreate
    ///         subscriptions. Defaults to ``True``.
    ///     session_name (str | None): Requested session name. Defaults to
    ///         ``Instro OPC UA Client``. Passing None uses the native default.
    ///     session_timeout (int | None): Requested session timeout in milliseconds.
    ///     session_nonce_length (int | None): CreateSession nonce length in bytes.
    ///     allow_plaintext_creds (bool): Allow sending a plaintext password for
    ///         username authentication. Defaults to ``False``.
    ///
    /// Returns:
    ///     OpcUaClient: An activated shared client.
    ///
    /// Raises:
    ///     TypeError: A keyword or argument type is unsupported.
    ///     ValueError: A setting is invalid.
    ///     OverflowError: An integer is outside the range of its connection setting.
    ///     OpcUaError: Native connection or activation fails.
    ///     KeyboardInterrupt: Python interrupts the connection wait.
    #[staticmethod]
    #[expect(
        clippy::too_many_arguments,
        reason = "Python exposes each connection setting as a named argument"
    )]
    #[pyo3(signature =  (
        endpoint_url,
        *,
        identity = None,
        security_policy = SecurityPolicy::None,
        security_mode = ua::MessageSecurityMode::None,
        application_name = config::APPLICATION_NAME,
        application_uri = config::APPLICATION_URI,
        product_uri = "",
        create_sample_keypair = false,
        ignore_clock_skew = false,
        recreate_subscriptions = true,
        trust_server_certs = false,
        verify_server_certs = true,
        certificate_path = None,
        private_key_path = None,
        pki_dir = None,
        preferred_locales = None,
        channel_lifetime = None,
        session_retry_limit = None,
        session_retry_initial_s = None,
        session_retry_max_s = None,
        keep_alive_interval_s = None,
        max_array_length = None,
        max_byte_string_length = None,
        max_chunk_count = None,
        max_chunk_size = None,
        max_incoming_chunk_size = None,
        max_message_size = None,
        max_string_length = None,
        max_failed_keep_alive_count = None,
        request_timeout_s = None,
        publish_timeout_s = None,
        min_publish_interval_ms = None,
        recreate_monitored_items_chunk = None,
        session_name = "Instro OPC UA Client",
        session_timeout = None,
        session_nonce_length = None,
        allow_plaintext_creds = false,
    ))]
    fn connect(
        py: Python<'_>,
        endpoint_url: String,
        identity: Option<IdentityToken>,
        #[pyo3(from_py_with = config::extract_security_policy)] security_policy: SecurityPolicy,
        #[pyo3(from_py_with = config::extract_security_mode)]
        security_mode: ua::MessageSecurityMode,
        application_name: &str,
        application_uri: &str,
        product_uri: &str,
        create_sample_keypair: bool,
        ignore_clock_skew: bool,
        recreate_subscriptions: bool,
        trust_server_certs: bool,
        verify_server_certs: bool,
        certificate_path: Option<PathBuf>,
        private_key_path: Option<PathBuf>,
        pki_dir: Option<PathBuf>,
        preferred_locales: Option<Vec<String>>,
        channel_lifetime: Option<u32>,
        session_retry_limit: Option<i32>,
        session_retry_initial_s: Option<f64>,
        session_retry_max_s: Option<f64>,
        keep_alive_interval_s: Option<f64>,
        max_array_length: Option<usize>,
        max_byte_string_length: Option<usize>,
        max_chunk_count: Option<usize>,
        max_chunk_size: Option<usize>,
        max_incoming_chunk_size: Option<usize>,
        max_message_size: Option<usize>,
        max_string_length: Option<usize>,
        max_failed_keep_alive_count: Option<u64>,
        request_timeout_s: Option<f64>,
        publish_timeout_s: Option<f64>,
        min_publish_interval_ms: Option<f64>,
        recreate_monitored_items_chunk: Option<usize>,
        session_name: Option<&str>,
        session_timeout: Option<u32>,
        session_nonce_length: Option<usize>,
        allow_plaintext_creds: bool,
    ) -> PyResult<Self> {
        let session_retry_limit = session_retry_limit
            .map(config::validate_retry_limit)
            .transpose()?;

        let session_retry_initial = session_retry_initial_s.map(normalize_secs).transpose()?;
        let session_retry_max = session_retry_max_s.map(normalize_secs).transpose()?;
        let keep_alive_interval = keep_alive_interval_s.map(normalize_secs).transpose()?;
        let min_publish_interval = min_publish_interval_ms.map(normalize_millis).transpose()?;
        let request_timeout = request_timeout_s.map(normalize_secs).transpose()?;
        let publish_timeout = publish_timeout_s.map(normalize_secs).transpose()?;
        let pki_dir = pki_dir.or_else(config::pki_dir);

        if keep_alive_interval.is_some_and(|interval| interval.is_zero()) {
            return Err(PyValueError::new_err("zero keep-alive interval"));
        }

        if min_publish_interval.is_some_and(|interval| {
            let now = Instant::now();
            now.checked_sub(interval).is_none() || now.checked_add(interval).is_none()
        }) {
            return Err(PyValueError::new_err("invalid minimum publish interval"));
        }

        config::validate_certificate_paths(
            certificate_path.as_deref(),
            private_key_path.as_deref(),
        )?;

        let mut builder = ClientBuilder::new()
            .application_name(application_name)
            .application_uri(application_uri)
            .product_uri(product_uri)
            .create_sample_keypair(create_sample_keypair)
            .trust_server_certs(trust_server_certs)
            .verify_server_certs(verify_server_certs)
            .recreate_subscriptions(recreate_subscriptions)
            .ignore_clock_skew(ignore_clock_skew);

        macro_rules! apply_options {
            ($($builder:ident . $method:ident),+ $(,)?) => {
                $(if let Some(value) = $method {
                    $builder = $builder.$method(value);
                })+
            };
        }

        apply_options! {
            builder.session_retry_limit,
            builder.session_retry_initial,
            builder.session_retry_max,
            builder.keep_alive_interval,
            builder.min_publish_interval,
            builder.request_timeout,
            builder.publish_timeout,
            builder.preferred_locales,
            builder.channel_lifetime,
            builder.max_array_length,
            builder.max_byte_string_length,
            builder.max_chunk_count,
            builder.max_chunk_size,
            builder.max_incoming_chunk_size,
            builder.max_message_size,
            builder.max_string_length,
            builder.max_failed_keep_alive_count,
            builder.recreate_monitored_items_chunk,
            builder.session_name,
            builder.session_timeout,
            builder.session_nonce_length,
            builder.pki_dir,
            builder.certificate_path,
            builder.private_key_path,
        }

        let factory = builder
            .client()
            .map_err(|errors| PyValueError::new_err(errors.join("; ")))?;

        if security_policy != SecurityPolicy::None {
            // async-opcua discards credential load errors and unwraps the missing
            // certificate or key during the secure handshake.
            let store = factory.certificate_store().read();
            store.read_own_cert().map_err(PyValueError::new_err)?;
            store.read_own_pkey().map_err(PyValueError::new_err)?;
        }

        let endpoint = ua::EndpointDescription::from((
            endpoint_url.as_str(),
            security_policy.to_uri(),
            security_mode,
        ));

        let identity = identity.map_or(opcua::client::IdentityToken::Anonymous, Into::into);

        let connector = DialUrl {
            url: &endpoint_url,
            require_encrypted_password: !allow_plaintext_creds
                && matches!(&identity, opcua::client::IdentityToken::UserName(..)),
        };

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
                .with_connector(connector)
                .user_identity_token(identity)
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
            // Discovery fails on the first connection failure.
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
    use tokio::net::TcpListener;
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

    pub(crate) async fn native_client(
        server: &TestServer,
        pki: &Path,
        max_array_length: usize,
    ) -> OpcUaClient {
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
            .max_array_length(max_array_length)
            .session_retry_initial(Duration::from_millis(1))
            .session_retry_max(Duration::from_millis(10))
            .client()
            .expect("native client configuration");

        let endpoint = ua::EndpointDescription::from(server.endpoint_url());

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
        let mut client = native_client(&server, pki.path(), 1000).await;
        let mut native_completion = client.shutdown();
        let (completion, controlled) = watch::channel(None);
        client.shutdown = controlled;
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
            .wait_for(Option::is_some)
            .await
            .expect("native session supervisor ended");
        assert!(poll!(disconnect.as_mut()).is_pending());

        completion.send_replace(Some(Err((ua::StatusCode::BadTimeout, "test".to_string()))));
        assert_eq!(failure_status(disconnect.await), ua::StatusCode::BadTimeout);
        Ok(())
    }

    #[tokio::test]
    async fn disconnect_during_real_recovery_finishes_native_loop() -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let client = native_client(&server, pki.path(), 1000)
            .await
            .activate()
            .await?;
        let shutdown = client.shutdown();
        let address = server
            .endpoint_url()
            .strip_prefix("opc.tcp://")
            .expect("opc.tcp endpoint URL")
            .to_owned();

        drop(server);
        tokio::time::timeout(Duration::from_secs(5), async {
            let listener = TcpListener::bind(address)
                .await
                .expect("listen for reconnect");
            let _reconnect = listener.accept().await.expect("client attempts reconnect");

            client.disconnect_async().await?;
            assert!(matches!(*shutdown.borrow(), Some(Ok(()))));
            Ok(())
        })
        .await
        .expect("native recovery and disconnection complete")
    }

    #[tokio::test]
    async fn activation_prefers_a_published_terminal_failure() -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let mut client = native_client(&server, pki.path(), 1000)
            .await
            .activate()
            .await?;
        let (_completion, shutdown) =
            watch::channel(Some(Err((ua::StatusCode::BadTimeout, "test".to_string()))));
        client.shutdown = shutdown;

        assert_eq!(
            failure_status(client.activate().await),
            ua::StatusCode::BadTimeout
        );
        Ok(())
    }

    #[tokio::test]
    async fn last_owner_drop_finishes_native_loop() -> PyResult<()> {
        let server = TestServer::builder().start().expect("server starts");
        let pki = tempfile::tempdir().expect("temporary PKI");
        let client = native_client(&server, pki.path(), 1000)
            .await
            .activate()
            .await?;
        let mut shutdown = client.shutdown();

        drop(client);
        shutdown
            .wait_for(Option::is_some)
            .await
            .expect("native session supervisor ended");

        Ok(())
    }
}
