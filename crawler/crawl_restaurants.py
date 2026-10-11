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
    "Quan_1": 1,
    "Quan_2": 4,
    "Quan_3": 5,
    "Quan_4": 6,
    "Quan_5": 7,
    "Quan_6": 8,
    "Quan_7": 9,
    "Quan_8": 10,
    "Quan_9": 11,
    "Quan_10": 12,
    "Quan_11": 13,
    "Quan_12": 14,
    "Quan_Binh_Thanh": 15,
    "Quan_Tan_Binh": 16,
    "Quan_Phu_Nhuan": 17,
    "Quan_Tan_Phu": 19,
    "Quan_Go_Vap": 2,
    "Quan_Binh_Tan": 18,
    "Quan_Thu_Duc": 693
}

CATE_IDS = {
    "Nhà Hàng": 1,
    "Ăn vặt & Vỉa hè": 11,
    "Cafe & Dessert": 2,
    "Quán ăn": 3,
    "Tiệm bánh": 6,
    "Các Món Chay": 56
}

def crawl_restaurants_list(total_pages):
    for district, district_id in DISTRICT_IDS.items():
        restaurant_list = []
        print(f"Đang thu thập dữ liệu từ {district}.")

        for cate, cate_id in CATE_IDS.items():
            print(f"Đang thu thập dữ liệu từ {cate}.")

            try:
                for page in range(1, total_pages + 1):
                    params = {
                    "t": int(time.time() * 1000),
                    "page": page,
                    "lat": "10.823099",
                    "lon": "106.629664",
                    "count": 300,
                    "districtId": district_id,
                    "cateId": cate_id,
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
                                "District": district,
                                "Category": cate
                            }
                            restaurant_list.append(res_info)

                    else:
                        print(f"Trang lỗi hoặc rỗng! Mã trạng thái: {response.status_code}")

                    time.sleep(2)

            except Exception as e:
                print(f"Lỗi truy xuất của quận {district} và {cate}: {e}\n")

        output_file = os.path.join(OUTPUT_DIR, f"restaurants_from_{district}.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(restaurant_list, f, ensure_ascii=False, indent=4)
        print(f"Thu thập thành công {len(restaurant_list)} quán của quận {district} vào {output_file}\n")

if __name__ == "__main__":
    crawl_restaurants_list(total_pages = 1)

