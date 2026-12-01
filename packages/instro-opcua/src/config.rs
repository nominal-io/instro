use std::hash::Hash;
use std::hash::Hasher;
use std::mem::discriminant;
use std::path::Path;
use std::path::PathBuf;
use std::time::Duration;

use opcua::client::IdentityToken as UaIdentityToken;
use opcua::crypto::SecurityPolicy as UaSecurityPolicy;
use opcua::types as ua;
use pyo3::exceptions::PyTypeError;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::values::MessageSecurityMode;

pub(crate) const APPLICATION_NAME: &str = "Nominal OPC UA Client";
pub(crate) const APPLICATION_URI: &str = "urn:nominal:opcua-client";

pub(crate) fn pki_dir() -> Option<PathBuf> {
    let Some(base) = dirs::data_local_dir() else {
        tracing::warn!(
            "Cannot locate the local data directory; using the native OPC UA PKI default"
        );
        return None;
    };

    Some(base.join("instro").join("opcua"))
}

/// Credentials used to authenticate one OPC UA session.
///
/// Create credentials with ``anonymous()``, ``user_name()``, or ``x509()``.
///
/// Examples:
///     >>> identity = IdentityToken.user_name("operator", "password")
///     >>> client = OpcUaClient.connect("opc.tcp://localhost:4840", identity=identity)
#[pyclass(frozen, from_py_object, module = "instro.unstable.opcua")]
#[derive(Clone)]
pub(crate) struct IdentityToken(UaIdentityToken);

impl From<IdentityToken> for UaIdentityToken {
    fn from(value: IdentityToken) -> Self {
        value.0
    }
}

#[pymethods]
impl IdentityToken {
    /// Create an anonymous identity.
    ///
    /// Returns:
    ///     IdentityToken: Anonymous session credentials.
    #[staticmethod]
    fn anonymous() -> Self {
        Self(UaIdentityToken::Anonymous)
    }

    /// Create an identity from a username and password.
    ///
    /// Args:
    ///     username (str): User name, including an empty name if the server permits it.
    ///     password (str): Password, including an empty password if the server permits it.
    ///
    /// Returns:
    ///     IdentityToken: Username session credentials.
    #[staticmethod]
    fn user_name(username: String, password: String) -> Self {
        Self(UaIdentityToken::new_user_name(username, password))
    }

    /// Read a user certificate and private key from filesystem paths.
    ///
    /// These credentials authenticate the user, separately from the application's
    /// certificate configured on the client.
    ///
    /// Args:
    ///     certificate_path (str | os.PathLike[str]): DER or PEM certificate path.
    ///     private_key_path (str | os.PathLike[str]): PEM private key path.
    ///
    /// Returns:
    ///     IdentityToken: Certificate session credentials.
    #[staticmethod]
    fn x509(certificate_path: PathBuf, private_key_path: PathBuf) -> PyResult<Self> {
        UaIdentityToken::new_x509_path(certificate_path, private_key_path)
            .map(Self)
            .map_err(crate::error::native)
    }
}

/// A supported OPC UA security policy, with case-insensitive name matching.
///
/// Accepts native policy names and full URIs. The AES policies also accept
/// ``Aes128Sha256RsaOaep`` and ``Aes256Sha256RsaPss`` without hyphens.
///
/// Args:
///     name (str): Case-insensitive canonical policy name, full URI, or supported AES alias.
///
/// Examples:
///     >>> SecurityPolicy("Basic256Sha256").name
///     'Basic256Sha256'
#[pyclass(
    frozen,
    from_py_object,
    eq,
    hash,
    module = "instro.unstable.opcua.types"
)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct SecurityPolicy(UaSecurityPolicy);

impl Hash for SecurityPolicy {
    fn hash<H: Hasher>(&self, state: &mut H) {
        discriminant(&self.0).hash(state);
    }
}

impl From<UaSecurityPolicy> for SecurityPolicy {
    fn from(value: UaSecurityPolicy) -> Self {
        Self(value)
    }
}

impl AsRef<UaSecurityPolicy> for SecurityPolicy {
    fn as_ref(&self) -> &UaSecurityPolicy {
        &self.0
    }
}

#[pymethods]
impl SecurityPolicy {
    /// Select a supported security policy by name or full URI.
    ///
    /// Args:
    ///     name (str): ``None``, ``Basic128Rsa15``, ``Basic256``,
    ///         ``Basic256Sha256``, ``Aes128-Sha256-RsaOaep``, or
    ///         ``Aes256-Sha256-RsaPss``; a matching full URI or AES alias also works.
    ///
    /// Returns:
    ///     SecurityPolicy: The selected policy.
    ///
    /// Examples:
    ///     >>> policy = SecurityPolicy("Basic256Sha256")
    ///     >>> policy.name
    ///     'Basic256Sha256'
    #[new]
    fn new(name: &str) -> PyResult<Self> {
        parse_security_policy(name).map(Self)
    }

    #[classattr]
    const NONE: Self = Self(UaSecurityPolicy::None);

    #[classattr]
    const BASIC128_RSA15: Self = Self(UaSecurityPolicy::Basic128Rsa15);

    #[classattr]
    const BASIC256: Self = Self(UaSecurityPolicy::Basic256);

    #[classattr]
    const BASIC256_SHA256: Self = Self(UaSecurityPolicy::Basic256Sha256);

    #[classattr]
    const AES128_SHA256_RSA_OAEP: Self = Self(UaSecurityPolicy::Aes128Sha256RsaOaep);

    #[classattr]
    const AES256_SHA256_RSA_PSS: Self = Self(UaSecurityPolicy::Aes256Sha256RsaPss);

    #[getter]
    /// str: The native canonical policy name.
    fn name(&self) -> PyResult<&'static str> {
        checked_security_policy(self.0).map(|policy| policy.to_str())
    }

    #[getter]
    /// str: The complete OPC Foundation policy URI.
    fn uri(&self) -> PyResult<&'static str> {
        checked_security_policy(self.0).map(|policy| policy.to_uri())
    }

    fn __str__(&self) -> PyResult<&'static str> {
        self.name()
    }

    fn __repr__(&self) -> PyResult<String> {
        self.name().map(|name| format!("SecurityPolicy({name:?})"))
    }
}

fn checked_security_policy(value: UaSecurityPolicy) -> PyResult<UaSecurityPolicy> {
    if value.is_supported() {
        Ok(value)
    } else {
        Err(PyValueError::new_err("unknown security policy"))
    }
}

fn parse_security_policy(name: &str) -> PyResult<UaSecurityPolicy> {
    const POLICIES: [UaSecurityPolicy; 6] = [
        UaSecurityPolicy::None,
        UaSecurityPolicy::Basic128Rsa15,
        UaSecurityPolicy::Basic256,
        UaSecurityPolicy::Basic256Sha256,
        UaSecurityPolicy::Aes128Sha256RsaOaep,
        UaSecurityPolicy::Aes256Sha256RsaPss,
    ];

    for policy in POLICIES {
        let matches_policy = name.eq_ignore_ascii_case(policy.to_str())
            || name.eq_ignore_ascii_case(policy.to_uri());

        if matches_policy {
            return Ok(policy);
        }
    }

    match name.to_ascii_lowercase().as_str() {
        "aes128sha256rsaoaep" => Ok(UaSecurityPolicy::Aes128Sha256RsaOaep),
        "aes256sha256rsapss" => Ok(UaSecurityPolicy::Aes256Sha256RsaPss),
        _ => Err(PyValueError::new_err(format!(
            "unknown security policy: {name:?}"
        ))),
    }
}

pub(crate) fn extract_security_policy(value: &Bound<'_, PyAny>) -> PyResult<UaSecurityPolicy> {
    if let Ok(policy) = value.extract::<SecurityPolicy>() {
        return checked_security_policy(*policy.as_ref());
    }

    let name = value
        .cast::<PyString>()
        .map_err(|_| PyTypeError::new_err("security_policy must be a SecurityPolicy or str"))?;
    parse_security_policy(name.to_str()?)
}

pub(crate) fn extract_security_mode(value: &Bound<'_, PyAny>) -> PyResult<ua::MessageSecurityMode> {
    use ua::MessageSecurityMode as Mode;

    if let Ok(mode) = value.extract::<MessageSecurityMode>() {
        return match mode.as_ref() {
            Mode::Invalid => Err(PyValueError::new_err("invalid security mode")),
            mode => Ok(*mode),
        };
    }

    let norm_name = value
        .cast::<PyString>()
        .map_err(|_| PyTypeError::new_err("security_mode must be a MessageSecurityMode or str"))?
        .to_str()?
        .to_ascii_lowercase();

    match norm_name.as_str() {
        "none" => Ok(Mode::None),
        "sign" => Ok(Mode::Sign),
        "signandencrypt" => Ok(Mode::SignAndEncrypt),
        _ => Err(PyValueError::new_err(format!(
            "unknown security mode: {norm_name:?}"
        ))),
    }
}

pub(crate) fn validate_retry_limit(limit: i32) -> PyResult<i32> {
    if limit < -1 {
        Err(PyValueError::new_err(
            "session_retry_limit must be -1, zero, or positive",
        ))
    } else {
        Ok(limit)
    }
}

pub(crate) fn validate_certificate_paths(
    certificate_path: Option<&Path>,
    private_key_path: Option<&Path>,
) -> PyResult<()> {
    if certificate_path.is_some() != private_key_path.is_some() {
        Err(PyValueError::new_err(
            "certificate_path and private_key_path must be supplied together",
        ))
    } else {
        Ok(())
    }
}

pub fn validate_interval(maybe_interval: f64) -> PyResult<f64> {
    if !maybe_interval.is_finite() || maybe_interval < 0.0 {
        Err(PyValueError::new_err(format!(
            "interval must be a finite number: found '{maybe_interval}' instead"
        )))
    } else {
        Ok(maybe_interval)
    }
}

pub fn normalize_millis(maybe_millis: f64) -> PyResult<Duration> {
    let interval = validate_interval(maybe_millis / 1000.0)?;
    Duration::try_from_secs_f64(interval).map_err(|_| {
        PyValueError::new_err(format!(
            "interval {maybe_millis}ms exceeds the native clock range"
        ))
    })
}

pub fn normalize_secs(maybe_secs: f64) -> PyResult<Duration> {
    let interval = validate_interval(maybe_secs)?;
    if interval > 365.0 * 24.0 * 60.0 * 60.0 {
        return Err(PyValueError::new_err("interval exceeds 365 days"));
    }

    Duration::try_from_secs_f64(interval).map_err(|_| {
        PyValueError::new_err(format!(
            "interval {interval}s exceeds the native clock range"
        ))
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<IdentityToken>()?;
    module.add_class::<SecurityPolicy>()
}
