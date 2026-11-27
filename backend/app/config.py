from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Incident Autopilot"
    database_url: str = "sqlite:///./data/incident_autopilot.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    api_access_token: str | None = None
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    groq_comparison_models: str = ""
    groq_timeout_seconds: float = 20
    model_pricing_usd_per_million: str = "{}"
    environment: str = "development"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def origins(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

    @property
    def comparison_models(self) -> list[str]:
        configured = [x.strip() for x in self.groq_comparison_models.split(",") if x.strip()]
        return list(dict.fromkeys([self.groq_model, *configured]))

    @property
    def model_pricing(self) -> dict[str, dict[str, float]]:
        import json

        try:
            data = json.loads(self.model_pricing_usd_per_million)
        except json.JSONDecodeError:
            return {}
        if not isinstance(data, dict):
            return {}
        pricing: dict[str, dict[str, float]] = {}
        for model, rates in data.items():
            if not isinstance(model, str) or not isinstance(rates, dict):
                continue
            try:
                input_rate = float(rates["input"])
                output_rate = float(rates["output"])
            except (KeyError, TypeError, ValueError):
                continue
            if input_rate >= 0 and output_rate >= 0:
                pricing[model] = {"input": input_rate, "output": output_rate}
        return pricing

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
