"""Custom application exceptions and error models."""

from typing import Any, Optional
from fastapi import Request
from fastapi.responses import JSONResponse


class LabelFlowException(Exception):
    """Base exception class for all LabelFlow business errors."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        error_code: str = "BAD_REQUEST",
        details: Optional[Any] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details


class InvalidPDFException(LabelFlowException):
    """Raised when an uploaded file is not a valid PDF or is corrupted."""

    def __init__(self, message: str, details: Optional[Any] = None):
        super().__init__(
            message=message,
            status_code=422,
            error_code="INVALID_PDF_FORMAT",
            details=details,
        )


class FileSizeExceededException(LabelFlowException):
    """Raised when an uploaded file exceeds the configured size limit."""

    def __init__(self, filename: str, max_size_mb: int, current_size_mb: float):
        super().__init__(
            message=f"File '{filename}' exceeds maximum allowed size of {max_size_mb} MB (received {current_size_mb:.2f} MB).",
            status_code=413,
            error_code="PAYLOAD_TOO_LARGE",
            details={"filename": filename, "max_mb": max_size_mb, "received_mb": current_size_mb},
        )


class MaxFilesExceededException(LabelFlowException):
    """Raised when the number of uploaded files exceeds the batch limit."""

    def __init__(self, max_files: int, received_count: int):
        super().__init__(
            message=f"Upload batch exceeds the maximum allowed count of {max_files} files (received {received_count}).",
            status_code=400,
            error_code="MAX_FILES_EXCEEDED",
            details={"max_files": max_files, "received_count": received_count},
        )


class PlatformMismatchException(LabelFlowException):
    """Raised when a user uploads shipping labels for a different marketplace on a dedicated platform cropper."""

    def __init__(self, expected_platform: str, detected_platforms: list[str]):
        detected_str = ", ".join(detected_platforms) if detected_platforms else "another platform"
        if any(p in ("Amazon", "Myntra") for p in detected_platforms):
            message = (
                f"Wrong Platform Label Detected: You are currently on the {expected_platform} Label Cropper, "
                f"but the uploaded PDF contains {detected_str} shipping label(s). "
                f"Dedicated {detected_str} support is currently Upcoming — please upload only {expected_platform} PDFs here."
            )
        else:
            message = (
                f"Wrong Platform Label Detected: You are currently on the {expected_platform} Label Cropper, "
                f"but the uploaded PDF contains {detected_str} shipping label(s). "
                f"Please upload only {expected_platform} PDFs here, or switch to the {detected_str} Cropper (or All-in-One Home Cropper)."
            )
        super().__init__(
            message=message,
            status_code=400,
            error_code="PLATFORM_MISMATCH",
            details={
                "expected_platform": expected_platform,
                "detected_platforms": detected_platforms,
            },
        )


async def label_flow_exception_handler(request: Request, exc: LabelFlowException) -> JSONResponse:
    """Handle custom application exceptions and format unified response."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {
                "code": exc.error_code,
                "message": exc.message,
                "details": exc.details,
            },
        },
    )
