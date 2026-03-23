from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Application
    app_name: str = "Guardian Agent Protocol"
    app_version: str = "1.0.0"
    debug: bool = False
    secret_key: str

    # Database
    db_host: str
    db_port: int = 3306
    db_name: str
    db_user: str
    db_password: str

    # Hedera Network
    hedera_network: str = "testnet"  # testnet | mainnet
    hedera_operator_id: str
    hedera_operator_key: str

    # HCS Topics
    hcs_intent_topic_id: str = ""   # Created at startup if empty
    hcs_audit_topic_id: str = ""

    # HTS
    hts_treasury_account_id: str
    hts_treasury_private_key: str
    hts_compliance_token_id: str = ""  # Created at startup if empty

    # Circuit Breaker
    circuit_breaker_contract_id: str = ""

    # JWT
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60

    @property
    def database_url(self) -> str:
        return (
            f"mysql+aiomysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    return Settings()