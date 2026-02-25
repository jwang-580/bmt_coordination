import os
from dataclasses import dataclass


def _load_env_file(path: str) -> None:
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if key and key not in os.environ:
                os.environ[key] = value


@dataclass
class Settings:
    graph_tenant_id: str
    graph_client_id: str
    graph_client_secret: str
    graph_user_id: str
    graph_scopes: str
    graph_webhook_validation_token: str

    llm_endpoint: str
    llm_model: str
    llm_max_tokens: int
    llm_temperature: float

    coordinator_address: str
    snapshot_to_self: bool
    data_dir: str



def load_settings(env_path: str | None = None) -> Settings:
    if env_path:
        _load_env_file(env_path)
    else:
        # Load user's .env first, then fall back to example.env for defaults
        _load_env_file(os.path.join(os.getcwd(), ".env"))
        _load_env_file(os.path.join(os.getcwd(), "config", "example.env"))

    def _get(name: str, default: str = "") -> str:
        return os.getenv(name, default)

    return Settings(
        graph_tenant_id=_get("GRAPH_TENANT_ID"),
        graph_client_id=_get("GRAPH_CLIENT_ID"),
        graph_client_secret=_get("GRAPH_CLIENT_SECRET"),
        graph_user_id=_get("GRAPH_USER_ID"),
        graph_scopes=_get("GRAPH_SCOPES", "https://graph.microsoft.com/.default"),
        graph_webhook_validation_token=_get("GRAPH_WEBHOOK_VALIDATION_TOKEN"),
        llm_endpoint=_get("LLM_ENDPOINT"),
        llm_model=_get("LLM_MODEL", "google/medgemma-27b-it"),
        llm_max_tokens=int(_get("LLM_MAX_TOKENS", "512")),
        llm_temperature=float(_get("LLM_TEMPERATURE", "0.2")),
        coordinator_address=_get("COORDINATOR_ADDRESS"),
        snapshot_to_self=_get("SNAPSHOT_TO_SELF", "true").lower() == "true",
        data_dir=_get("DATA_DIR", os.path.join(os.getcwd(), "data")),
    )
