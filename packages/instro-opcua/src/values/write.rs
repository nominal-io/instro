use opcua::types as ua;
use pyo3::conversion::FromPyObjectOwned;
use pyo3::exceptions::PyTypeError;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBool;
use pyo3::types::PyBytes;
use pyo3::types::PyFloat;
use pyo3::types::PyInt;
use pyo3::types::PyList;
use pyo3::types::PySequence;
use pyo3::types::PyString;
use pyo3::types::PyTuple;

use super::EnumField;
use super::ExpandedNodeId;
use super::LocalizedText;
use super::NodeId;
use super::QualifiedName;
use super::StatusCode;
use super::XmlElement;

pub(crate) fn data_type(value: &Bound<'_, PyAny>) -> PyResult<ua::DataTypeId> {
    let class = value
        .py()
        .import("instro.unstable.opcua.types")?
        .getattr("DataType")?;
    if !value.is_instance(&class)? {
        return Err(PyTypeError::new_err("dtype must be a DataType"));
    }

    ua::DataTypeId::try_from(value.extract::<u32>()?)
        .map_err(|_| PyValueError::new_err("unsupported write data type"))
}

fn array_items<'a, 'py>(value: &'a Bound<'py, PyAny>) -> Option<&'a Bound<'py, PySequence>> {
    if let Ok(list) = value.cast::<PyList>() {
        return Some(list.as_sequence());
    }

    value
        .cast::<PyTuple>()
        .ok()
        .map(|tuple| tuple.as_sequence())
}

fn default_type(value: &Bound<'_, PyAny>) -> PyResult<ua::DataTypeId> {
    use ua::DataTypeId as D;

    let item = if let Some(items) = array_items(value) {
        items.try_iter()?.next().transpose()?.ok_or_else(|| {
            PyValueError::new_err("an empty list or tuple requires an explicit dtype")
        })?
    } else {
        value.clone()
    };

    let py = item.py();
    let dtype = match &item {
        v if v.is_instance_of::<PyBool>() => D::Boolean,
        v if v.is_exact_instance_of::<PyInt>() => D::Int64,
        v if v.is_instance_of::<PyFloat>() => D::Double,
        v if v.is_instance_of::<PyString>() => D::String,
        v if v.is_instance_of::<PyBytes>() => D::ByteString,
        v if v.is_instance_of::<XmlElement>() => D::XmlElement,
        v if v.is_instance_of::<NodeId>() => D::NodeId,
        v if v.is_instance_of::<ExpandedNodeId>() => D::ExpandedNodeId,
        v if v.is_instance_of::<StatusCode>() => D::StatusCode,
        v if v.is_instance_of::<QualifiedName>() => D::QualifiedName,
        v if v.is_instance_of::<LocalizedText>() => D::LocalizedText,
        v if v.is_instance_of::<EnumField>() => D::EnumField,
        v if v.is_instance_of::<PyInt>()
            && v.is_instance(&py.import("enum")?.getattr("IntEnum")?)? =>
        {
            D::Int32
        }
        v if v.is_instance_of::<PyInt>() => D::Int64,
        v if v.is_instance(&py.import("uuid")?.getattr("UUID")?)? => D::Guid,
        _ => {
            return Err(PyTypeError::new_err(
                "expected a writable scalar or a list or tuple of writable scalars",
            ));
        }
    };

    Ok(dtype)
}

pub(crate) fn encode(
    value: &Bound<'_, PyAny>,
    dtype: Option<ua::DataTypeId>,
) -> PyResult<ua::Variant> {
    use ua::DataTypeId as D;

    let dtype = dtype.map_or_else(|| default_type(value), Ok)?;

    match dtype {
        D::Boolean => extract::<bool>(value),
        D::SByte => scalar_or_array(value, extract_integer::<i8>),
        D::Byte => scalar_or_array(value, extract_integer::<u8>),
        D::Int16 => scalar_or_array(value, extract_integer::<i16>),
        D::UInt16 => scalar_or_array(value, extract_integer::<u16>),
        D::Int32 => scalar_or_array(value, extract_integer::<i32>),
        D::UInt32 => scalar_or_array(value, extract_integer::<u32>),
        D::Int64 => scalar_or_array(value, extract_integer::<i64>),
        D::UInt64 => scalar_or_array(value, extract_integer::<u64>),
        D::XmlElement => extract::<XmlElement>(value),
        D::NodeId => extract::<NodeId>(value),
        D::ExpandedNodeId => extract::<ExpandedNodeId>(value),
        D::StatusCode => extract::<StatusCode>(value),
        D::QualifiedName => extract::<QualifiedName>(value),
        D::LocalizedText => extract::<LocalizedText>(value),
        D::EnumField => extract::<EnumField>(value),
        D::Double => scalar_or_array(value, double),
        D::String => extract::<String>(value),
        D::Guid => extract::<uuid::Uuid>(value),

        D::ByteString => scalar_or_array(value, |item| {
            let bytes = item.cast::<PyBytes>()?.as_bytes().to_vec();
            Ok(ua::ByteString::from(bytes))
        }),
        D::DateTime => scalar_or_array(value, |item| {
            crate::time::datetime_from_unix_nanos(extract_integer(item)?)
        }),
        D::Float => scalar_or_array(value, |item| {
            let wide = double(item)?;
            let narrow = wide as f32;
            if wide.is_finite() && !narrow.is_finite() {
                return Err(PyValueError::new_err(
                    "value exceeds the OPC UA Float range",
                ));
            }

            Ok(narrow)
        }),
        _ => Err(PyValueError::new_err(format!(
            "unsupported write data type: {dtype:?}"
        ))),
    }
}

fn extract<T>(value: &Bound<'_, PyAny>) -> PyResult<ua::Variant>
where
    T: for<'py> FromPyObjectOwned<'py> + ua::VariantType + ua::IntoVariant,
{
    scalar_or_array(value, |item| item.extract::<T>().map_err(Into::into))
}

fn extract_integer<T>(value: &Bound<'_, PyAny>) -> PyResult<T>
where
    T: for<'py> FromPyObjectOwned<'py>,
{
    if value.is_instance_of::<PyBool>() {
        return Err(PyTypeError::new_err("expected an integer"));
    }

    value.extract().map_err(Into::into)
}

fn double(value: &Bound<'_, PyAny>) -> PyResult<f64> {
    if value.is_instance_of::<PyBool>() {
        return Err(PyTypeError::new_err("expected a real number"));
    }

    value.extract()
}

fn scalar_or_array<T: ua::VariantType + ua::IntoVariant>(
    value: &Bound<'_, PyAny>,
    convert: impl Fn(&Bound<'_, PyAny>) -> PyResult<T>,
) -> PyResult<ua::Variant> {
    let Some(items) = array_items(value) else {
        return convert(value).map(Into::into);
    };

    let values = items
        .try_iter()?
        .map(|item| convert(&item?).map(Into::into))
        .collect::<PyResult<Vec<ua::Variant>>>()?;

    let array = ua::Array::new(T::variant_type_id(), values)
        .map_err(|error| PyValueError::new_err(error.to_string()))?;

    Ok(ua::Variant::Array(Box::new(array)))
}
