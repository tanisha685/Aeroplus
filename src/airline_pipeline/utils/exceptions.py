"""Custom exception hierarchy for the Aeroplus pipeline."""


class PipelineError(Exception):
    """Base exception for all Aeroplus pipeline errors."""


class ConfigError(PipelineError):
    """Raised when pipeline configuration is missing, malformed, or invalid."""


class SchemaError(PipelineError):
    """Raised when input data violates the expected schema."""


class QualityError(PipelineError):
    """Raised when data quality checks or thresholds fail."""


class IngestionError(PipelineError):
    """Raised when raw data ingestion fails."""


class StorageError(PipelineError):
    """Raised when reading from or writing to a storage backend fails."""
