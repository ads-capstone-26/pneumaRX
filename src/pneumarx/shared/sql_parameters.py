"""Flat JSON bind-value contract shared by planning, execution and review."""
import math

class ParameterBindingError(ValueError):
    """Malformed bind values eligible for bounded SQL-plan repair."""

def validate_parameters(values):
    if not isinstance(values, list):
        raise ParameterBindingError('parameters must be a flat JSON array in placeholder order')
    for index, value in enumerate(values):
        if value is None or type(value) in (str, bool, int):
            continue
        if type(value) is float and math.isfinite(value):
            continue
        raise ParameterBindingError(
            f'parameters[{index}] must be a JSON scalar (string, finite number, boolean or null); '
            'objects such as {name,type,value} and nested arrays are not SQL bind values. '
            'Use the intended scalar value without changing its meaning; encode timestamps as strings.')
    return values
