import { useEffect, useState, type FormEvent } from "react";

const statusMessages = {
  checking: "Checking the local Ada backend…",
  unavailable: "Local Ada backend unavailable",
  disconnected: "Disconnected",
  connected: "Connected to Ada through Tesla",
};

type ConnectionStatus = keyof typeof statusMessages;

async function adaRequest(options: RequestInit = {}) {
  const response = await fetch("/api/ada", { ...options, cache: "no-store" });
  const result = await response.json().catch(() => null);
  if (!response.ok || typeof result?.connected !== "boolean") {
    throw new Error(result?.detail || "Start the local Ada backend and try again.");
  }
  return result.connected ? "connected" : "disconnected";
}

export function AdaConnection() {
  const [status, setStatus] = useState<ConnectionStatus>("checking");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const connected = status === "connected";

  useEffect(() => {
    if (busy) return;
    const controller = new AbortController();
    const refresh = () => {
      adaRequest({ signal: controller.signal }).then(
        (nextStatus) => {
          if (!controller.signal.aborted) setStatus(nextStatus);
        },
        () => {
          if (!controller.signal.aborted) setStatus("unavailable");
        },
      );
    };
    refresh();
    const timer = window.setInterval(refresh, 10_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [busy]);

  const updateConnection = async (options: RequestInit) => {
    setBusy(true);
    setError("");
    try {
      setStatus(await adaRequest(options));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "SSH connection failed.");
    } finally {
      setBusy(false);
    }
  };

  const signIn = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const username = form.elements.namedItem("username") as HTMLInputElement;
    const teslaPassword = form.elements.namedItem("tesla_password") as HTMLInputElement;
    const adaPassword = form.elements.namedItem("ada_password") as HTMLInputElement;
    const body = JSON.stringify({
      username: username.value.trim(),
      tesla_password: teslaPassword.value,
      ada_password: adaPassword.value,
    });
    teslaPassword.value = "";
    adaPassword.value = "";
    void updateConnection({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
    });
  };

  let message = statusMessages[status];
  if (busy) message = connected ? "Disconnecting…" : "Connecting through Tesla…";

  return (
    <section className="review-setup ada-connection" aria-labelledby="ada-title">
      <div>
        <h1 id="ada-title" className="section-title">Ada GPU server</h1>
        <p className="review-setup__description">Sign in to Tesla first, then Ada. This page manages the SSH session.</p>
      </div>
      <p className="review-setup__status" role="status">{message}</p>
      {error && <p className="ada-connection__error" role="alert">{error}</p>}
      {connected ? (
        <button
          type="button"
          className="filled-button start-button"
          disabled={busy}
          onClick={() => void updateConnection({ method: "DELETE" })}
        >
          Disconnect
        </button>
      ) : (
        <form className="ada-connection__form" action="/api/ada" method="post" onSubmit={signIn}>
          <label>
            University username
            <input name="username" autoComplete="username" maxLength={64} required disabled={busy} />
          </label>
          <label>
            Tesla password
            <input name="tesla_password" type="password" autoComplete="off" maxLength={1024} required disabled={busy} />
          </label>
          <label>
            Ada password
            <input name="ada_password" type="password" autoComplete="off" maxLength={1024} required disabled={busy} />
          </label>
          <button type="submit" className="filled-button start-button" disabled={busy}>
            Connect to Ada
          </button>
        </form>
      )}
    </section>
  );
}
