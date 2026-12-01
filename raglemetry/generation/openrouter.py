import time
import requests

from raglemetry.generation.provider import LLMProvider, LLMResponse
from raglemetry.config import OPENROUTER_API_KEY, OPENROUTER_MODEL, LLM_TIMEOUT


class OpenRouterProvider(LLMProvider):
    def __init__(self, api_key: str = OPENROUTER_API_KEY, model: str = OPENROUTER_MODEL):
        self.api_key = api_key
        self.model = model
        self.base_url = "https://openrouter.ai/api/v1"
        
        if not self.api_key:
            raise ValueError("OPENROUTER_API_KEY not set")
    
    def health_check(self) -> bool:
        try:
            response = requests.get(
                f"{self.base_url}/models",
                headers=self._get_headers(),
                timeout=5
            )
            return response.status_code == 200
        except Exception:
            return False
    
    def _get_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": "https://github.com/Devjosef/raglemetry",
            "X-Title": "Raglemetry",
            "Content-Type": "application/json",
        }
    
    def generate(self, prompt: str) -> LLMResponse:
        start_time = time.time()
        
        try:
            response = requests.post(
                f"{self.base_url}/chat/completions",
                headers=self._get_headers(),
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.7,
                    "max_tokens": 1024,
                },
                timeout=LLM_TIMEOUT / 1000
            )
            response.raise_for_status()
            
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            
            latency_ms = (time.time() - start_time) * 1000
            
            return LLMResponse(
                text=text,
                model=self.model,
                input_tokens=data.get("usage", {}).get("prompt_tokens"),
                output_tokens=data.get("usage", {}).get("completion_tokens"),
                latency_ms=latency_ms
            )
        
        except requests.exceptions.Timeout:
            raise TimeoutError(f"OpenRouter timed out after {LLM_TIMEOUT} ms")
        except requests.exceptions.HTTPError as e:
            raise RuntimeError(f"OpenRouter returned HTTP {e.response.status_code}: {e.response.text}")
        except Exception as e:
            raise RuntimeError(f"OpenRouter request failed: {e}")
