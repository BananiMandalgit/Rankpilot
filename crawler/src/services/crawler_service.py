from dataclasses import dataclass, field
import requests

from ..core.config import CrawlerConfig
from ..parsers.html_parser import PageData, extract_page_data_from_html


@dataclass(slots=True)
class CrawlerService:
    config: CrawlerConfig = field(default_factory=CrawlerConfig)

    def describe(self) -> dict[str, str | int | float | bool]:
        return {
            'timeout_seconds': self.config.timeout_seconds,
            'user_agent': self.config.user_agent,
            'max_pages': self.config.max_pages,
            'respect_robots_txt': self.config.respect_robots_txt,
        }

    def fetch_and_extract(self, url: str) -> PageData:
        try:
            response = requests.get(
                url,
                timeout=self.config.timeout_seconds,
                headers={"User-Agent": self.config.user_agent},
            )
            response.raise_for_status()
        except requests.exceptions.RequestException as e:
            return PageData(url=url, error=f"Could not fetch page: {str(e)}")

        return extract_page_data_from_html(
            response.text,
            url,
            status_code=response.status_code,
        )