import time
import requests

from raglemetry.generation.provider import LLMProvider, LLMResponse
from raglemetry.config import OLLAMA_BASE_URL, OLLAMA_MODEL


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str = OLLAMA_BASE_URL, model: str = OLLAMA_MODEL):
        self.base_url = base_url.rstrip("/")
        self.model = model
    
    def health_check(self) -> bool:
        try:
            response = requests.get(
                f"{self.base_url}/api/tags",
                timeout=5
            )
            return response.status_code == 200
        except Exception:
            return False
    
    def generate(self, prompt: str) -> LLMResponse:
        start_time = time.time()
        
        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.2},
                },
                timeout=120
            )
            response.raise_for_status()
            
            data = response.json()
            text = data.get("response", "")
            
            latency_ms = (time.time() - start_time) * 1000
            
            return LLMResponse(
                text=text,
                model=self.model,
                input_tokens=None,
                output_tokens=None,
                latency_ms=latency_ms
            )
        
        except requests.exceptions.Timeout:
            raise TimeoutError("Ollama timed out.")
        except requests.exceptions.ConnectionError:
            raise RuntimeError(f"Ollama unavailable at {self.base_url}.")
        except requests.exceptions.HTTPError as e:
            raise RuntimeError(f"Ollama returned HTTP {e.response.status_code}: {e.response.text}")
        except Exception as e:
            raise RuntimeError(f"Ollama request failed: {e}")
