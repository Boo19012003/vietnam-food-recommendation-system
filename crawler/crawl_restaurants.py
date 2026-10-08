import requests
import json
import time
import os
from datetime import date
from dotenv import load_dotenv

load_dotenv()

BASE_URL = 'https://www.foody.vn/__get/Place/HomeListPlace'
OUTPUT_DIR = "data"

if not os.path.exists(OUTPUT_DIR):
    os.makedirs(OUTPUT_DIR)

headers = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "en-US,en;q=0.9,vi;q=0.8,vi-VN;q=0.7",
    "dnt": "1",
    "priority": "u=1, i",
    "referer": "https://www.foody.vn/",
    "sec-ch-ua": '"Chromium";v="154", "Microsoft Edge";v="154", "Not A(Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36 Edg/154.0.0.0",
    "x-requested-with": "XMLHttpRequest"
}

cookies = {
    "flg": "vn",
    "_ga": os.getenv("FOODY_GA_COOKIE"),
    "_gcl_au": os.getenv("FOODY_GCL_AU"),
    "gcat": "food",
    "fd.keys": "",
    "floc": "217",
    "__ondemand_sessionid": os.getenv("FOODY_SESSION_ID")
}

DISTRICT_IDS = {
    "Quận 1": 1,
    "Quận 2": 4,
    "Quận 3": 5,
    "Quận 4": 6,
    "Quận 5": 7,
    "Quận 6": 8,
    "Quận 7": 9,
    "Quận 8": 10,
    "Quận 9": 11,
    "Quận 10": 12,
    "Quận 11": 13,
    "Quận 12": 14,
    "Quận Bình Thạnh": 15,
    "Quận Tân Bình": 16,
    "Quận Phú Nhuận": 17,
    "Quận Tân Phú": 19,
    "Quận Gò Vấp": 2,
    "Quận Bình Tân": 18,
    "Quận Thủ Đức": 693,
    "Bình chánh": 696,
    "Quận Nhà Bè": 699,
    "Quận Hóc Môn": 695,
    "Quận Củ Chi": 694,
    "Quận Cần Giờ": 698
}

def crawl_restaurants_list(total_pages):
    for key, value in DISTRICT_IDS.items():
        restaurant_list = []
        print(f"\n Đang thu thập dữ liệu từ quận {key}...")

        try:
            for page in range(1, total_pages + 1):
                params = {
                "t": int(time.time() * 1000),
                "page": page,
                "lat": "10.823099",
                "lon": "106.629664",
                "count": 500,
                "districtId": value,
                "cateId": "",
                "cuisineId": "",
                "isReputation": "",
                "type": "1"
                }

                response = requests.get(BASE_URL, headers=headers, cookies=cookies, params=params, timeout=15)

                if response.status_code == 200 and response.text.strip():
                    data = response.json()
                    items = data.get("Items", []) or data.get("Data", [])

                    for item in items:
                        res_info = {
                            "Id": item.get("Id"),
                            "Name": item.get("Name"),
                            "Url": item.get("Url"),
                            "Address": item.get("Address"),
                            "AvgRating": item.get("AvgRating"),
                            "TotalReviews": item.get("TotalReviews"),
                            "Latitude": item.get("Latitude"),
                            "Longitude": item.get("Longitude"),
                            "Distance": item.get("Distance"),
                            "District": key
                        }
                        restaurant_list.append(res_info)

                    print(f"Trang {page}: Lấy được {len(items)} quán.")
                else:
                    print(f"Trang {page} lỗi hoặc rỗng! Mã trạng thái: {response.status_code}")

                time.sleep(3)
            
            if restaurant_list:
                output_file = os.path.join(OUTPUT_DIR, f"restaurants_from_{key}.json")
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(restaurant_list, f, ensure_ascii=False, indent=4)
                print(f"==> Thu thập thành công {len(restaurant_list)} quán của quận {key} vào {output_file}")

        except Exception as e:
            print(f"Lỗi truy xuất của quận {key}: {e}")

if __name__ == "__main__":
    crawl_restaurants_list(total_pages=1)