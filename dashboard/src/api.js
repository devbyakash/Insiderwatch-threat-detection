import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export async function call(path, body) {
  let reply;
  try {
    reply = await fetch(`/api/admin${path}`, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The server can't be reached. Is it running?");
  }
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) {
    if (reply.status === 401 && path !== "/login") window.dispatchEvent(new Event("logged-out"));
    throw new ApiError(reply.status, typeof data.detail === "string" ? data.detail : `Something went wrong (${reply.status})`);
  }
  return data;
}

/** Load a path and keep it fresh. Old data stays visible if a refresh fails. */
export function useData(path, seconds = 5) {
  const [state, setState] = useState({ path: null, data: null, error: null });
  const newest = useRef(0);
  const load = useCallback(async () => {
    const turn = ++newest.current; // A slow old answer must not replace a newer one
    try {
      const data = await call(path);
      if (turn === newest.current) setState({ path, data, error: null });
    } catch (error) {
      if (turn === newest.current) {
        setState((old) => ({ path, data: old.path === path && error.status !== 404 ? old.data : null, error: error.message }));
      }
    }
  }, [path]);
  useEffect(() => {
    load();
    const timer = setInterval(() => !document.hidden && load(), seconds * 1000);
    return () => {
      clearInterval(timer);
      newest.current++;
    };
  }, [load, seconds]);
  const current = state.path === path;
  return { data: current ? state.data : null, error: current ? state.error : null, reload: load };
}
