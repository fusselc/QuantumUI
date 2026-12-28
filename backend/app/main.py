from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.router import router
from app.services.container_runner import SandboxUnavailableError, load_sandbox_config


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Validate trusted server-side sandbox configuration at startup so invalid modes fail closed.
    load_sandbox_config()
    yield


app = FastAPI(
    title="QuantumUI API",
    version="0.1.0",
    description="No-code, open-source quantum cloud gateway connecting natural language to real quantum computers.",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS middleware for local frontend dev
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health")
def health_check() -> dict[str, str]:
    sandbox_config = load_sandbox_config()
    return {
        "status": "healthy",
        "service": "QuantumUI Core Engine",
        "version": "0.1.0",
        "default_backend": "aer_simulator",
        "sandbox_mode": sandbox_config.mode,
    }


# RFC 9457 validation error handler
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "type": "https://quantumui.org/errors/validation-error",
            "title": "Invalid Request Parameters",
            "status": 422,
            "detail": str(exc),
            "instance": str(request.url),
        },
    )


# RFC 9457 fail-closed container sandbox unavailability handler
@app.exception_handler(SandboxUnavailableError)
async def sandbox_unavailable_exception_handler(
    request: Request,
    exc: SandboxUnavailableError,
) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "type": "https://quantumui.org/errors/sandbox-unavailable",
            "title": "Execution Sandbox Unavailable",
            "status": 503,
            "detail": str(exc),
            "instance": str(request.url),
        },
    )
