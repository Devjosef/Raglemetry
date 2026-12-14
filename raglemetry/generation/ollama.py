import os
import time
from typing import Optional
import requests

from raglemetry.generation.provider import LLMProvider, LLMResponse
from raglemetry.config import OLLAMA_BASE_URL, OLLAMA_MODEL


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: Optional[str] = None, model: Optional[str] = None):
        resolved_url = base_url if base_url is not None else os.getenv("OLLAMA_BASE_URL", OLLAMA_BASE_URL)
        resolved_model = model if model is not None else os.getenv("OLLAMA_MODEL", OLLAMA_MODEL)
        self.base_url = resolved_url.rstrip("/")
        self.model = resolved_model
    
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
        start_time = time.perf_counter()
        
        try:
            response = requests.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "keep_alive": "2m",
                    "options": {
                        "temperature": 0.2,
                        "num_predict": 300,
                    },
                },
                timeout=120
            )
            response.raise_for_status()
            
            data = response.json()
            text = data.get("response", "")
            
            latency_ms = (time.perf_counter() - start_time) * 1000
            
            return LLMResponse(
                text=text,
                model=self.model,
                input_tokens=data.get("prompt_eval_count"),
                output_tokens=data.get("eval_count"),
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