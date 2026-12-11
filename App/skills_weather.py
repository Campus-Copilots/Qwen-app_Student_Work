import re
import requests
from datetime import datetime

def get_weather_data(city_code="101110101"):
    try:
        url = f"http://t.weather.itboy.net/api/weather/city/{city_code}"
        res = requests.get(url, timeout=5)
        data = res.json()
        today_info = data['data']['forecast'][0]
        current_temp = data['data']['wendu']
        high = today_info['high'].replace('高温 ', '')
        low = today_info['low'].replace('低温 ', '')
        weather_type = today_info['type']
        return current_temp, high, low, weather_type
    except Exception as e:
        print("天气接口报错:", e)
        return None, None, None, None

def get_weather_full(city_name="西安市", city_code="101110101"):
    try:
        url = f"http://t.weather.itboy.net/api/weather/city/{city_code}"
        res = requests.get(url, timeout=6)
        data = res.json()
        today = data["data"]["forecast"][0]

        def _num(text):
            m = re.search(r"-?\d+(?:\.\d+)?", str(text or ""))
            return float(m.group()) if m else None

        return {
            "ok": True,
            "city": data.get("cityInfo", {}).get("city") or city_name,
            "temp": _num(data["data"].get("wendu")),
            "type": today.get("type"),
            "high": _num(today.get("high")),
            "low": _num(today.get("low")),
            "humidity": _num(data["data"].get("shidu")),
            "quality": data["data"].get("quality"),
            "aqi": _num(today.get("aqi")),
            "windDir": today.get("fx"),
            "windLevel": _num((today.get("fl") or "").replace("级", "")),
            "sunrise": today.get("sunrise"),
            "sunset": today.get("sunset"),
            "notice": today.get("notice"),
            "updated": datetime.now().isoformat(timespec="seconds"),
        }
    except Exception as e:
        print("天气接口报错:", e)
        return {"ok": False, "error": str(e)}

def get_weather_text_for_llm(city_name="西安市", city_code="101110101"):
    current_temp, high, low, weather_type = get_weather_data(city_code)
    if current_temp is None: return ""
    return f"当前{city_name}的天气是：{weather_type}，气温 {current_temp}°C，最高温 {high}，最低温 {low}。"