import os
import json

OUTPUT_DIR = "data"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "filtered_restaurants.json")

if not os.path.exists(OUTPUT_DIR):
    os.makedirs(OUTPUT_DIR)

list_path_file = os.listdir('data')
new_restaurant_list = []

for file in list_path_file:
    if file.endswith('.json'):
        with open('data/' + file, 'r', encoding='utf-8') as f:
            restaurant_list = json.load(f)
        
        for restaurant in restaurant_list:
            if restaurant['TotalReviews'] > 10:
                new_restaurant_list.append(restaurant)

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    json.dump(new_restaurant_list, f, ensure_ascii=False, indent=4)
print(f"Lưu thành công {len(new_restaurant_list)} quán vào {OUTPUT_FILE}")