"""Explicit column rename mappings for flights and airports datasets."""

import pandas as pd

FLIGHT_COLUMN_MAP: dict[str, str] = {
    "Year": "year",
    "Quarter": "quarter",
    "Month": "month",
    "DayofMonth": "day_of_month",
    "DayOfWeek": "day_of_week",
    "FlightDate": "flight_date",
    "Reporting_Airline": "reporting_airline",
    "Flight_Number_Reporting_Airline": "flight_number",
    "Tail_Number": "tail_number",
    "OriginAirportID": "origin_airport_id",
    "Origin": "origin",
    "DestAirportID": "dest_airport_id",
    "Dest": "dest",
    "CRSDepTime": "crs_dep_time",
    "DepTime": "dep_time",
    "DepDelay": "dep_delay",
    "CRSArrTime": "crs_arr_time",
    "ArrTime": "arr_time",
    "ArrDelay": "arr_delay",
    "Cancelled": "cancelled",
    "CancellationCode": "cancellation_code",
    "Diverted": "diverted",
    "CRSElapsedTime": "crs_elapsed_time",
    "ActualElapsedTime": "actual_elapsed_time",
    "AirTime": "air_time",
    "Distance": "distance",
    "CarrierDelay": "carrier_delay",
    "WeatherDelay": "weather_delay",
    "NASDelay": "nas_delay",
    "SecurityDelay": "security_delay",
    "LateAircraftDelay": "late_aircraft_delay",
}

AIRPORT_COLUMN_MAP: dict[str, str] = {
    "id": "airport_id",
    "ident": "ident",
    "type": "type",
    "name": "name",
    "latitude_deg": "latitude_deg",
    "longitude_deg": "longitude_deg",
    "iso_country": "iso_country",
    "iso_region": "iso_region",
    "municipality": "municipality",
    "iata_code": "iata_code",
    "icao_code": "icao_code",
}


def rename_flights(df: pd.DataFrame) -> pd.DataFrame:
    """Return a new DataFrame with flight columns renamed to snake_case."""
    return df.rename(columns=FLIGHT_COLUMN_MAP)


def rename_airports(df: pd.DataFrame) -> pd.DataFrame:
    """Return a new DataFrame with airport columns renamed per standard schema."""
    return df.rename(columns=AIRPORT_COLUMN_MAP)
