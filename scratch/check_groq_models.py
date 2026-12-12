import os
import requests
from dotenv import load_dotenv

load_dotenv()

key = os.getenv("GROQ_API_KEY")
print(f"Key exists: {key is not None}")

res = requests.get(
    "https://api.groq.com/openai/v1/models",
    headers={"Authorization": f"Bearer {key}"}
)
print("Status:", res.status_code)
try:
    models = res.json()
    qwen_models = [m["id"] for m in models["data"] if "qwen" in m["id"]]
    print("Qwen models on Groq:", qwen_models)
    print("All models:", [m["id"] for m in models["data"]])
except Exception as e:
    print("Error parsing:", e)
    print(res.text)
