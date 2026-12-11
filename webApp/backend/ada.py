"""Loopback-only Ada connection for the local review app."""

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Annotated

import asyncssh
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

from webApp.backend.review import (
    audio_setup_status, inspect_ada, latest_saved_review, review_models, review_status, start_audio_setup, start_review,
)


TESLA = "tesla.ce.pdn.ac.lk"
ADA = "10.40.18.12"
UI_ORIGIN = "http://127.0.0.1:5173"
LOCAL_HOSTS = {"127.0.0.1:5173", "127.0.0.1:8000"}


class AdaCredentials(BaseModel):
    username: Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")]
    tesla_password: Annotated[SecretStr, Field(min_length=1, max_length=1024)]
    ada_password: Annotated[SecretStr, Field(min_length=1, max_length=1024)]


async def open_hop(host, name, username, password, known_hosts, **options):
    # AsyncSSH retains its options. Clear the callback's credential after login.
    def take_password():
        nonlocal password
        secret, password = password, None
        return secret.get_secret_value() if secret is not None else None

    try:
        return await asyncssh.connect(
            host,
            username=username,
            password=take_password,
            known_hosts=known_hosts,
            config=None,
            public_key_auth=False,
            agent_path=None,
            connect_timeout=15,
            keepalive_interval=60,
            **options,
        )
    except asyncssh.HostKeyNotVerifiable:
        raise HTTPException(409, f"Verify the {name} host key in Windows OpenSSH first.") from None
    except asyncssh.PermissionDenied:
        raise HTTPException(401, f"{name} rejected the sign-in.") from None
    except (OSError, asyncssh.Error):
        raise HTTPException(502, f"Could not connect to {name}. Check the SSH route and try again.") from None
    finally:
        password = None


class AdaSession:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.tesla = None
        self.ada = None

    @property
    def connected(self):
        return all(conn is not None and not conn.is_closed() for conn in (self.tesla, self.ada))

    async def close(self):
        connections = (self.ada, self.tesla)
        self.ada = self.tesla = None
        for connection in connections:
            if connection is not None:
                connection.close()
        for connection in connections:
            if connection is not None:
                await connection.wait_closed()

    async def connect(self, credentials):
        async with self.lock:
            if self.connected:
                raise HTTPException(409, "Ada is already connected. Disconnect before signing in again.")
            await self.close()
            host_key_file = Path(os.environ.get("ARTS_ADA_KNOWN_HOSTS", Path.home() / ".ssh" / "known_hosts"))
            try:
                known_hosts = asyncssh.read_known_hosts(str(host_key_file))
            except FileNotFoundError:
                raise HTTPException(409, "Verify the Tesla and Ada host keys in Windows OpenSSH first.") from None
            except (OSError, ValueError):
                raise HTTPException(409, "The app cannot read its SSH host-key file. Check the local Ada setup.") from None

            self.tesla = await open_hop(
                TESLA, "Tesla", credentials.username, credentials.tesla_password, known_hosts
            )
            try:
                self.ada = await open_hop(
                    ADA, "Ada", credentials.username, credentials.ada_password, known_hosts,
                    tunnel=self.tesla,
                )
                if not self.connected:
                    raise HTTPException(502, "The SSH connection closed during sign-in.")
            finally:
                if not self.connected:
                    await self.close()


@asynccontextmanager
async def lifespan(app):
    app.state.ada_session = AdaSession()
    app.state.review_job = None
    app.state.saved_review = latest_saved_review()
    app.state.audio_setup_folder = None
    try:
        yield
    finally:
        await app.state.ada_session.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_api_route("/api/ada/inspect", inspect_ada, methods=["POST"])
app.add_api_route("/api/ada/audio-setup", start_audio_setup, methods=["POST"])
app.add_api_route("/api/ada/audio-setup", audio_setup_status, methods=["GET"])
app.add_api_route("/api/ada/review", start_review, methods=["POST"])
app.add_api_route("/api/ada/review", review_status, methods=["GET"])
app.add_api_route("/api/ada/models", review_models, methods=["GET"])


@app.middleware("http")
async def local_requests(request, call_next):
    host = request.headers.get("host")
    origin = request.headers.get("origin")
    if host not in LOCAL_HOSTS or (request.method != "GET" and origin != UI_ORIGIN):
        return JSONResponse({"detail": "Open the local review app at 127.0.0.1:5173."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_credentials(_request, _error):
    # The default validation response can echo malformed request fields.
    return JSONResponse({"detail": "Enter your university username and both passwords."}, status_code=422)


@app.get("/api/ada")
async def status(request: Request):
    return {"connected": request.app.state.ada_session.connected}


@app.post("/api/ada")
async def connect(request: Request, credentials: AdaCredentials):
    await request.app.state.ada_session.connect(credentials)
    return {"connected": True}


@app.delete("/api/ada")
async def disconnect(request: Request):
    session = request.app.state.ada_session
    async with session.lock:
        await session.close()
    return {"connected": False}
