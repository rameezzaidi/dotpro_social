"""Built-in city list for location autocomplete (works offline). Pakistan first, then major cities worldwide."""
_BY_COUNTRY = {
    "Pakistan": "Karachi, Lahore, Islamabad, Rawalpindi, Faisalabad, Multan, Peshawar, Quetta, Hyderabad, Gujranwala, Sialkot, Bahawalpur, Sargodha, Sukkur, Larkana, Mardan, Abbottabad, Mingora, Gujrat, Sahiwal, Jhelum, Sheikhupura, Rahim Yar Khan, Dera Ghazi Khan, Kasur, Okara, Mirpur Khas, Nawabshah, Jacobabad, Chiniot, Kohat, Bannu, Dera Ismail Khan, Muzaffarabad, Mirpur, Gilgit, Skardu, Hunza, Gwadar, Turbat, Khuzdar, Wah Cantt, Taxila, Attock, Mianwali, Bhakkar, Jhang, Vehari, Khanewal, Sadiqabad, Burewala, Hafizabad, Narowal, Mandi Bahauddin, Swabi, Charsadda, Nowshera, Mansehra, Haripur, Chakwal, Jamshoro, Thatta, Badin, Khairpur, Shikarpur, Dadu, Kotri, Gojra, Toba Tek Singh, Pakpattan, Lodhran, Muzaffargarh, Layyah, Rajanpur, Sibi, Zhob, Chaman",
    "United Arab Emirates": "Dubai, Abu Dhabi, Sharjah, Ajman, Ras Al Khaimah, Fujairah, Al Ain",
    "Saudi Arabia": "Riyadh, Jeddah, Mecca, Medina, Dammam, Khobar, Tabuk, Abha, Jubail, Yanbu, Taif",
    "Qatar": "Doha", "Kuwait": "Kuwait City", "Bahrain": "Manama", "Oman": "Muscat, Salalah",
    "India": "Mumbai, Delhi, Bengaluru, Hyderabad, Chennai, Kolkata, Pune, Ahmedabad, Jaipur, Surat, Lucknow, Chandigarh, Noida, Gurugram, Kochi, Indore, Bhopal, Nagpur, Coimbatore",
    "Bangladesh": "Dhaka, Chittagong, Sylhet, Khulna, Rajshahi", "Sri Lanka": "Colombo, Kandy", "Nepal": "Kathmandu",
    "Afghanistan": "Kabul, Kandahar, Herat", "Iran": "Tehran, Mashhad, Isfahan, Shiraz, Tabriz",
    "Turkey": "Istanbul, Ankara, Izmir, Bursa, Antalya", "Egypt": "Cairo, Alexandria, Giza", "Jordan": "Amman",
    "Lebanon": "Beirut", "Iraq": "Baghdad, Erbil, Basra", "Morocco": "Casablanca, Rabat, Marrakesh",
    "Nigeria": "Lagos, Abuja, Kano", "Kenya": "Nairobi, Mombasa", "South Africa": "Johannesburg, Cape Town, Durban, Pretoria",
    "Ethiopia": "Addis Ababa", "Ghana": "Accra",
    "United Kingdom": "London, Manchester, Birmingham, Leeds, Glasgow, Edinburgh, Liverpool, Bristol, Sheffield, Bradford, Leicester, Cardiff, Belfast, Nottingham, Slough",
    "Ireland": "Dublin, Cork", "Germany": "Berlin, Munich, Hamburg, Frankfurt, Cologne, Stuttgart, Düsseldorf",
    "France": "Paris, Lyon, Marseille, Toulouse", "Spain": "Madrid, Barcelona, Valencia, Seville", "Italy": "Rome, Milan, Naples, Turin",
    "Netherlands": "Amsterdam, Rotterdam, The Hague, Utrecht, Eindhoven", "Belgium": "Brussels, Antwerp",
    "Switzerland": "Zurich, Geneva, Basel", "Austria": "Vienna", "Sweden": "Stockholm, Gothenburg", "Norway": "Oslo",
    "Denmark": "Copenhagen", "Finland": "Helsinki", "Poland": "Warsaw, Krakow", "Portugal": "Lisbon, Porto",
    "Greece": "Athens", "Czechia": "Prague", "Hungary": "Budapest", "Romania": "Bucharest", "Ukraine": "Kyiv", "Russia": "Moscow, Saint Petersburg",
    "United States": "New York, Los Angeles, Chicago, Houston, San Francisco, San Jose, Seattle, Austin, Boston, Washington, Dallas, Atlanta, Miami, Denver, Phoenix, Philadelphia, San Diego, Detroit, Las Vegas, Portland, Minneapolis, Charlotte",
    "Canada": "Toronto, Vancouver, Montreal, Calgary, Ottawa, Edmonton, Mississauga, Winnipeg",
    "Mexico": "Mexico City, Guadalajara, Monterrey", "Brazil": "São Paulo, Rio de Janeiro, Brasília", "Argentina": "Buenos Aires",
    "Colombia": "Bogotá, Medellín", "Chile": "Santiago", "Peru": "Lima",
    "China": "Beijing, Shanghai, Shenzhen, Guangzhou, Hong Kong, Chengdu, Hangzhou", "Japan": "Tokyo, Osaka, Kyoto, Yokohama, Nagoya",
    "South Korea": "Seoul, Busan", "Singapore": "Singapore", "Malaysia": "Kuala Lumpur, Penang, Johor Bahru",
    "Indonesia": "Jakarta, Surabaya, Bandung", "Thailand": "Bangkok, Chiang Mai, Phuket", "Vietnam": "Ho Chi Minh City, Hanoi",
    "Philippines": "Manila, Cebu, Davao", "Australia": "Sydney, Melbourne, Brisbane, Perth, Adelaide, Canberra", "New Zealand": "Auckland, Wellington",
    "Uzbekistan": "Tashkent", "Kazakhstan": "Almaty, Astana", "Azerbaijan": "Baku",
}
CITIES = []
for _country, _names in _BY_COUNTRY.items():
    for _n in _names.split(", "):
        CITIES.append("%s, %s" % (_n.strip(), _country) if _n.strip() != _country else _country)
