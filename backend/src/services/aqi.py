"""AQI conversions for provider evidence.

IMPORTANT: ``pm25_to_us_epa_aqi`` produces a US EPA AQI estimate from a
PM2.5 concentration. It is NOT the CPCB National AQI and must never be
labelled or presented as such. Forecast evidence carries its own
``source_provider``/``source_model`` provenance so consumers can distinguish
it from station observations and from CPCB AQI.
"""

# US EPA PM2.5 breakpoints (µg/m³): (C_low, C_high, AQI_low, AQI_high)
_PM25_BREAKPOINTS = (
    (0.0, 12.0, 0, 50),
    (12.1, 35.4, 51, 100),
    (35.5, 55.4, 101, 150),
    (55.5, 150.4, 151, 200),
    (150.5, 250.4, 201, 300),
    (250.5, 500.4, 301, 400),
    (500.5, 1000.4, 401, 500),
)


def pm25_to_us_epa_aqi(pm25_ugm3: float) -> float:
    """Convert a PM2.5 concentration (µg/m³) to a US EPA AQI value.

    Uses the standard piecewise-linear breakpoint interpolation. Returns
    500 for concentrations above the top breakpoint.
    """
    if pm25_ugm3 is None or pm25_ugm3 < 0:
        raise ValueError("PM2.5 concentration must be a non-negative number.")
    for c_low, c_high, aqi_low, aqi_high in _PM25_BREAKPOINTS:
        if c_low <= pm25_ugm3 <= c_high:
            if c_high == c_low:
                return float(aqi_high)
            return (
                (aqi_high - aqi_low) / (c_high - c_low)
            ) * (pm25_ugm3 - c_low) + aqi_low
    return 500.0
