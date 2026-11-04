from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict


@dataclass
class Device(ABC):
    udid: str
    name: str
    os_version: str
    platform: str  # "android" | "ios"

    def meta(self) -> dict:
        return asdict(self)

    @abstractmethod
    def install(self, artifact: str) -> None: ...

    @abstractmethod
    def is_installed(self, app_id: str) -> bool: ...

    @abstractmethod
    def launch(self, app: dict) -> None: ...

    @abstractmethod
    def stop(self, app: dict) -> None: ...

    @abstractmethod
    def set_proxy(self, pc_ip: str, port: int, mode: str) -> str:
        """Point device HTTP traffic at the proxy. Returns a human-readable note."""

    @abstractmethod
    def clear_proxy(self, port: int) -> None: ...

    @abstractmethod
    def install_ca_cert(self, cert_path: str) -> str: ...
