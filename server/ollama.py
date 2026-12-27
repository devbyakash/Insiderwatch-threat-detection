"""Talks to Ollama, which runs the language model on this PC. Nothing is sent over the internet."""

import http.client
import ipaddress
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import urlsplit

from .explain import Unavailable

TIMEOUT = 180                      # Loading the model on a busy 8 GB PC can take a minute
KEEP_LOADED = "2m"                 # Then its 2 GB of memory is free again
OPTIONS = {"num_ctx": 2048, "num_predict": 200}  # A small context needs less memory


def is_this_pc(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def connect(url: str, model: str) -> Callable[..., str] | None:
    """A function that asks the model, or None if it's switched off."""
    if not model or model.lower() == "off":
        return None
    if not is_this_pc(url):
        raise ValueError("INSIDERWATCH_OLLAMA must be on this PC, because alerts are private")
    if "cloud" in model.lower():
        raise ValueError("INSIDERWATCH_LLM can't be a cloud model, because alerts are private")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # Never through a proxy

    def ask(prompt: str, attempt: int = 0, schema: dict | None = None, timeout: float = TIMEOUT) -> str:
        """With a schema, the answer is always JSON of that shape."""
        body = {"model": model, "prompt": prompt, "stream": False, "keep_alive": KEEP_LOADED,
                "options": {**OPTIONS, "temperature": 0.4 * attempt, "seed": attempt}}
        if schema:
            body["format"] = schema
        request = urllib.request.Request(f"{url.rstrip('/')}/api/generate", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with opener.open(request, timeout=timeout) as reply:
                return str(json.load(reply)["response"])
        except urllib.error.HTTPError as error:
            raise Unavailable(f"Ollama said {error.code}: {error.read(300).decode(errors='replace')}") from None
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as error:
            raise Unavailable(str(error) or type(error).__name__) from None

    return ask
