"""Deterministic verified geographic resolver for Global Intelligence.

Resolves real coordinates and city/region/country names across all six inhabited
continents without substituting the tenant HQ country or timezone for foreign
operations. When a location cannot be verified, returns None so callers emit
"Localisation non déterminée" and timezone=None rather than inventing data.
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone


UNKNOWN_LOCATION_LABEL = "Localisation non déterminée"


@dataclass(frozen=True, slots=True)
class ResolvedGeo:
    latitude: float
    longitude: float
    country: str
    country_code: str
    region: str | None
    city: str | None
    continent: str
    timezone: str
    precision: str = "city_center_verified"
    source: str = "avenqo_verified_gazetteer"


def _norm(value: str | None) -> str:
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(value).strip().lower())
    ascii_str = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_str.replace("-", " ").replace("_", " ").replace(".", "").split())


_COUNTRY_INFO: dict[str, tuple[str, str, str]] = {
    # code: (name_fr, continent, default_tz)
    "CA": ("Canada", "Amérique du Nord", "America/Toronto"),
    "US": ("États-Unis", "Amérique du Nord", "America/New_York"),
    "MX": ("Mexique", "Amérique du Nord", "America/Mexico_City"),
    "BR": ("Brésil", "Amérique du Sud", "America/Sao_Paulo"),
    "AR": ("Argentine", "Amérique du Sud", "America/Argentina/Buenos_Aires"),
    "CL": ("Chili", "Amérique du Sud", "America/Santiago"),
    "CO": ("Colombie", "Amérique du Sud", "America/Bogota"),
    "PE": ("Pérou", "Amérique du Sud", "America/Lima"),
    "EC": ("Équateur", "Amérique du Sud", "America/Guayaquil"),
    "UY": ("Uruguay", "Amérique du Sud", "America/Montevideo"),
    "FR": ("France", "Europe", "Europe/Paris"),
    "GB": ("Royaume-Uni", "Europe", "Europe/London"),
    "RO": ("Roumanie", "Europe", "Europe/Bucharest"),
    "DE": ("Allemagne", "Europe", "Europe/Berlin"),
    "ES": ("Espagne", "Europe", "Europe/Madrid"),
    "IT": ("Italie", "Europe", "Europe/Rome"),
    "PT": ("Portugal", "Europe", "Europe/Lisbon"),
    "BE": ("Belgique", "Europe", "Europe/Brussels"),
    "NL": ("Pays-Bas", "Europe", "Europe/Amsterdam"),
    "CH": ("Suisse", "Europe", "Europe/Zurich"),
    "AT": ("Autriche", "Europe", "Europe/Vienna"),
    "PL": ("Pologne", "Europe", "Europe/Warsaw"),
    "CZ": ("Tchéquie", "Europe", "Europe/Prague"),
    "SE": ("Suède", "Europe", "Europe/Stockholm"),
    "NO": ("Norvège", "Europe", "Europe/Oslo"),
    "DK": ("Danemark", "Europe", "Europe/Copenhagen"),
    "FI": ("Finlande", "Europe", "Europe/Helsinki"),
    "IE": ("Irlande", "Europe", "Europe/Dublin"),
    "GR": ("Grèce", "Europe", "Europe/Athens"),
    "TR": ("Turquie", "Europe", "Europe/Istanbul"),
    "UA": ("Ukraine", "Europe", "Europe/Kyiv"),
    "CN": ("Chine", "Asie", "Asia/Shanghai"),
    "HK": ("Hong Kong", "Asie", "Asia/Hong_Kong"),
    "TW": ("Taïwan", "Asie", "Asia/Taipei"),
    "JP": ("Japon", "Asie", "Asia/Tokyo"),
    "KR": ("Corée du Sud", "Asie", "Asia/Seoul"),
    "SG": ("Singapour", "Asie", "Asia/Singapore"),
    "TH": ("Thaïlande", "Asie", "Asia/Bangkok"),
    "MY": ("Malaisie", "Asie", "Asia/Kuala_Lumpur"),
    "ID": ("Indonésie", "Asie", "Asia/Jakarta"),
    "PH": ("Philippines", "Asie", "Asia/Manila"),
    "VN": ("Viêt Nam", "Asie", "Asia/Ho_Chi_Minh"),
    "IN": ("Inde", "Asie", "Asia/Kolkata"),
    "AE": ("Émirats arabes unis", "Asie", "Asia/Dubai"),
    "QA": ("Qatar", "Asie", "Asia/Qatar"),
    "SA": ("Arabie saoudite", "Asie", "Asia/Riyadh"),
    "IL": ("Israël", "Asie", "Asia/Jerusalem"),
    "ZA": ("Afrique du Sud", "Afrique", "Africa/Johannesburg"),
    "EG": ("Égypte", "Afrique", "Africa/Cairo"),
    "MA": ("Maroc", "Afrique", "Africa/Casablanca"),
    "DZ": ("Algérie", "Afrique", "Africa/Algiers"),
    "TN": ("Tunisie", "Afrique", "Africa/Tunis"),
    "NG": ("Nigéria", "Afrique", "Africa/Lagos"),
    "KE": ("Kenya", "Afrique", "Africa/Nairobi"),
    "ET": ("Éthiopie", "Afrique", "Africa/Addis_Ababa"),
    "GH": ("Ghana", "Afrique", "Africa/Accra"),
    "SN": ("Sénégal", "Afrique", "Africa/Dakar"),
    "CI": ("Côte d'Ivoire", "Afrique", "Africa/Abidjan"),
    "AU": ("Australie", "Océanie", "Australia/Sydney"),
    "NZ": ("Nouvelle-Zélande", "Océanie", "Pacific/Auckland"),
}

_COUNTRY_ALIASES: dict[str, str] = {
    "ca": "CA", "can": "CA", "canada": "CA",
    "us": "US", "usa": "US", "united states": "US", "united states of america": "US", "etats unis": "US", "etats-unis": "US",
    "mx": "MX", "mexico": "MX", "mexique": "MX",
    "br": "BR", "brazil": "BR", "bresil": "BR",
    "ar": "AR", "argentina": "AR", "argentine": "AR",
    "cl": "CL", "chile": "CL", "chili": "CL",
    "co": "CO", "colombia": "CO", "colombie": "CO",
    "pe": "PE", "peru": "PE", "perou": "PE",
    "ec": "EC", "ecuador": "EC", "equateur": "EC",
    "uy": "UY", "uruguay": "UY",
    "fr": "FR", "france": "FR",
    "gb": "GB", "uk": "GB", "united kingdom": "GB", "royaume uni": "GB", "great britain": "GB", "angleterre": "GB", "england": "GB",
    "ro": "RO", "romania": "RO", "roumanie": "RO",
    "de": "DE", "germany": "DE", "allemagne": "DE", "deutschland": "DE",
    "es": "ES", "spain": "ES", "espagne": "ES", "espana": "ES",
    "it": "IT", "italy": "IT", "italie": "IT", "italia": "IT",
    "pt": "PT", "portugal": "PT",
    "be": "BE", "belgium": "BE", "belgique": "BE",
    "nl": "NL", "netherlands": "NL", "pays bas": "NL", "holland": "NL",
    "ch": "CH", "switzerland": "CH", "suisse": "CH",
    "at": "AT", "austria": "AT", "autriche": "AT",
    "pl": "PL", "poland": "PL", "pologne": "PL",
    "cz": "CZ", "czechia": "CZ", "czech republic": "CZ", "tchequie": "CZ",
    "se": "SE", "sweden": "SE", "suede": "SE",
    "no": "NO", "norway": "NO", "norvege": "NO",
    "dk": "DK", "denmark": "DK", "danemark": "DK",
    "fi": "FI", "finland": "FI", "finlande": "FI",
    "ie": "IE", "ireland": "IE", "irlande": "IE",
    "gr": "GR", "greece": "GR", "grece": "GR",
    "tr": "TR", "turkey": "TR", "turkiye": "TR", "turquie": "TR",
    "ua": "UA", "ukraine": "UA",
    "cn": "CN", "china": "CN", "chine": "CN", "prc": "CN",
    "hk": "HK", "hong kong": "HK",
    "tw": "TW", "taiwan": "TW",
    "jp": "JP", "japan": "JP", "japon": "JP",
    "kr": "KR", "south korea": "KR", "korea": "KR", "coree du sud": "KR",
    "sg": "SG", "singapore": "SG", "singapour": "SG",
    "th": "TH", "thailand": "TH", "thailande": "TH",
    "my": "MY", "malaysia": "MY", "malaisie": "MY",
    "id": "ID", "indonesia": "ID", "indonesie": "ID",
    "ph": "PH", "philippines": "PH",
    "vn": "VN", "vietnam": "VN", "viet nam": "VN",
    "in": "IN", "india": "IN", "inde": "IN",
    "ae": "AE", "uae": "AE", "united arab emirates": "AE", "emirats arabes unis": "AE", "dubai": "AE",
    "qa": "QA", "qatar": "QA",
    "sa": "SA", "saudi arabia": "SA", "arabie saoudite": "SA",
    "il": "IL", "israel": "IL",
    "za": "ZA", "south africa": "ZA", "afrique du sud": "ZA",
    "eg": "EG", "egypt": "EG", "egypte": "EG",
    "ma": "MA", "morocco": "MA", "maroc": "MA",
    "dz": "DZ", "algeria": "DZ", "algerie": "DZ",
    "tn": "TN", "tunisia": "TN", "tunisie": "TN",
    "ng": "NG", "nigeria": "NG",
    "ke": "KE", "kenya": "KE",
    "et": "ET", "ethiopia": "ET", "ethiopie": "ET",
    "gh": "GH", "ghana": "GH",
    "sn": "SN", "senegal": "SN",
    "ci": "CI", "ivory coast": "CI", "cote divoire": "CI",
    "au": "AU", "australia": "AU", "australie": "AU",
    "nz": "NZ", "new zealand": "NZ", "nouvelle zelande": "NZ",
}

# Tuple: (city_display, region_display, country_code, lat, lng, tz)
_CITY_ENTRIES: tuple[tuple[str, str, str, float, float, str], ...] = (
    # --- China & East Asia (delivery_jl.csv = Jilin!) ---
    ("Jilin", "Jilin", "CN", 43.8378, 126.5496, "Asia/Shanghai"),
    ("Changchun", "Jilin", "CN", 43.8171, 125.3235, "Asia/Shanghai"),
    ("Shenyang", "Liaoning", "CN", 41.8057, 123.4315, "Asia/Shanghai"),
    ("Harbin", "Heilongjiang", "CN", 45.8038, 126.5349, "Asia/Shanghai"),
    ("Dalian", "Liaoning", "CN", 38.9140, 121.6147, "Asia/Shanghai"),
    ("Beijing", "Beijing", "CN", 39.9042, 116.4074, "Asia/Shanghai"),
    ("Shanghai", "Shanghai", "CN", 31.2304, 121.4737, "Asia/Shanghai"),
    ("Shenzhen", "Guangdong", "CN", 22.5431, 114.0579, "Asia/Shanghai"),
    ("Guangzhou", "Guangdong", "CN", 23.1291, 113.2644, "Asia/Shanghai"),

    ("Hangzhou", "Zhejiang", "CN", 30.2741, 120.1551, "Asia/Shanghai"),
    ("Chengdu", "Sichuan", "CN", 30.5728, 104.0668, "Asia/Shanghai"),
    ("Chongqing", "Chongqing", "CN", 29.5630, 106.5516, "Asia/Shanghai"),
    ("Wuhan", "Hubei", "CN", 30.5928, 114.3055, "Asia/Shanghai"),
    ("Nanjing", "Jiangsu", "CN", 32.0603, 118.7969, "Asia/Shanghai"),
    ("Tianjin", "Tianjin", "CN", 39.3434, 117.3616, "Asia/Shanghai"),
    ("Xi'an", "Shaanxi", "CN", 34.3416, 108.9398, "Asia/Shanghai"),
    ("Suzhou", "Jiangsu", "CN", 31.2989, 120.5853, "Asia/Shanghai"),
    ("Qingdao", "Shandong", "CN", 36.0671, 120.3826, "Asia/Shanghai"),
    ("Yantai", "Shandong", "CN", 37.4638, 121.4479, "Asia/Shanghai"),
    ("Hong Kong", "Hong Kong", "HK", 22.3193, 114.1694, "Asia/Hong_Kong"),
    ("Taipei", "Taipei", "TW", 25.0330, 121.5654, "Asia/Taipei"),
    ("Tokyo", "Tokyo", "JP", 35.6762, 139.6503, "Asia/Tokyo"),
    ("Osaka", "Osaka", "JP", 34.6937, 135.5023, "Asia/Tokyo"),
    ("Yokohama", "Kanagawa", "JP", 35.4437, 139.6380, "Asia/Tokyo"),
    ("Kyoto", "Kyoto", "JP", 35.0116, 135.7681, "Asia/Tokyo"),
    ("Nagoya", "Aichi", "JP", 35.1815, 136.9066, "Asia/Tokyo"),
    ("Seoul", "Seoul", "KR", 37.5665, 126.9780, "Asia/Seoul"),
    ("Busan", "Busan", "KR", 35.1796, 129.0756, "Asia/Seoul"),
    # --- South / SE Asia & Middle East ---
    ("Singapore", "Singapore", "SG", 1.3521, 103.8198, "Asia/Singapore"),
    ("Bangkok", "Bangkok", "TH", 13.7563, 100.5018, "Asia/Bangkok"),
    ("Kuala Lumpur", "Kuala Lumpur", "MY", 3.1390, 101.6869, "Asia/Kuala_Lumpur"),
    ("Jakarta", "Jakarta", "ID", -6.2088, 106.8456, "Asia/Jakarta"),
    ("Manila", "Metro Manila", "PH", 14.5995, 120.9842, "Asia/Manila"),
    ("Ho Chi Minh City", "Ho Chi Minh", "VN", 10.8231, 106.6297, "Asia/Ho_Chi_Minh"),
    ("Hanoi", "Hanoi", "VN", 21.0285, 105.8542, "Asia/Ho_Chi_Minh"),
    ("Mumbai", "Maharashtra", "IN", 19.0760, 72.8777, "Asia/Kolkata"),
    ("Delhi", "Delhi", "IN", 28.6139, 77.2090, "Asia/Kolkata"),
    ("Bengaluru", "Karnataka", "IN", 12.9716, 77.5946, "Asia/Kolkata"),
    ("Dubai", "Dubai", "AE", 25.2048, 55.2708, "Asia/Dubai"),
    ("Abu Dhabi", "Abu Dhabi", "AE", 24.4539, 54.3773, "Asia/Dubai"),
    ("Doha", "Doha", "QA", 25.2854, 51.5310, "Asia/Qatar"),
    ("Riyadh", "Riyadh", "SA", 24.7136, 46.6753, "Asia/Riyadh"),
    ("Tel Aviv", "Tel Aviv", "IL", 32.0853, 34.7818, "Asia/Jerusalem"),
    # --- Canada ---
    ("Montréal", "Québec", "CA", 45.5017, -73.5673, "America/Toronto"),
    ("Québec", "Québec", "CA", 46.8139, -71.2080, "America/Toronto"),
    ("Laval", "Québec", "CA", 45.6066, -73.7124, "America/Toronto"),
    ("Longueuil", "Québec", "CA", 45.5312, -73.5181, "America/Toronto"),
    ("Gatineau", "Québec", "CA", 45.4765, -75.7013, "America/Toronto"),
    ("Sherbrooke", "Québec", "CA", 45.4042, -71.8929, "America/Toronto"),
    ("Trois-Rivières", "Québec", "CA", 46.3432, -72.5477, "America/Toronto"),
    ("Saguenay", "Québec", "CA", 48.4280, -71.0685, "America/Toronto"),
    ("Ottawa", "Ontario", "CA", 45.4215, -75.6972, "America/Toronto"),
    ("Toronto", "Ontario", "CA", 43.6532, -79.3832, "America/Toronto"),
    ("Mississauga", "Ontario", "CA", 43.5890, -79.6441, "America/Toronto"),
    ("Brampton", "Ontario", "CA", 43.7315, -79.7624, "America/Toronto"),
    ("Hamilton", "Ontario", "CA", 43.2557, -79.8711, "America/Toronto"),
    ("London", "Ontario", "CA", 42.9849, -81.2453, "America/Toronto"),
    ("Kitchener", "Ontario", "CA", 43.4516, -80.4925, "America/Toronto"),
    ("Waterloo", "Ontario", "CA", 43.4643, -80.5204, "America/Toronto"),
    ("Windsor", "Ontario", "CA", 42.3149, -83.0364, "America/Toronto"),
    ("Markham", "Ontario", "CA", 43.8561, -79.3370, "America/Toronto"),
    ("Vaughan", "Ontario", "CA", 43.8361, -79.4983, "America/Toronto"),
    ("Winnipeg", "Manitoba", "CA", 49.8951, -97.1384, "America/Winnipeg"),
    ("Regina", "Saskatchewan", "CA", 50.4452, -104.6189, "America/Regina"),
    ("Saskatoon", "Saskatchewan", "CA", 52.1579, -106.6702, "America/Regina"),
    ("Calgary", "Alberta", "CA", 51.0447, -114.0719, "America/Edmonton"),
    ("Edmonton", "Alberta", "CA", 53.5461, -113.4938, "America/Edmonton"),
    ("Vancouver", "British Columbia", "CA", 49.2827, -123.1207, "America/Vancouver"),
    ("Victoria", "British Columbia", "CA", 48.4284, -123.3656, "America/Vancouver"),
    ("Surrey", "British Columbia", "CA", 49.1913, -122.8490, "America/Vancouver"),
    ("Halifax", "Nova Scotia", "CA", 44.6488, -63.5752, "America/Halifax"),
    ("Moncton", "New Brunswick", "CA", 46.0878, -64.7782, "America/Moncton"),
    ("Fredericton", "New Brunswick", "CA", 45.9636, -66.6431, "America/Moncton"),
    ("Charlottetown", "Prince Edward Island", "CA", 46.2382, -63.1311, "America/Halifax"),
    ("St. John's", "Newfoundland and Labrador", "CA", 47.5615, -52.7126, "America/St_Johns"),
    # --- United States (Superstore-utf8.csv major cities) ---
    ("New York City", "New York", "US", 40.7128, -74.0060, "America/New_York"),
    ("Los Angeles", "California", "US", 34.0522, -118.2437, "America/Los_Angeles"),
    ("Chicago", "Illinois", "US", 41.8781, -87.6298, "America/Chicago"),
    ("Houston", "Texas", "US", 29.7604, -95.3698, "America/Chicago"),
    ("Phoenix", "Arizona", "US", 33.4484, -112.0740, "America/Phoenix"),
    ("Philadelphia", "Pennsylvania", "US", 39.9526, -75.1652, "America/New_York"),
    ("San Antonio", "Texas", "US", 29.4241, -98.4936, "America/Chicago"),
    ("San Diego", "California", "US", 32.7157, -117.1611, "America/Los_Angeles"),
    ("Dallas", "Texas", "US", 32.7767, -96.7970, "America/Chicago"),
    ("San Jose", "California", "US", 37.3382, -121.8863, "America/Los_Angeles"),
    ("San Francisco", "California", "US", 37.7749, -122.4194, "America/Los_Angeles"),
    ("Seattle", "Washington", "US", 47.6062, -122.3321, "America/Los_Angeles"),
    ("Austin", "Texas", "US", 30.2672, -97.7431, "America/Chicago"),
    ("Jacksonville", "Florida", "US", 30.3322, -81.6557, "America/New_York"),
    ("Columbus", "Ohio", "US", 39.9612, -82.9988, "America/New_York"),
    ("Columbus", "Indiana", "US", 39.2014, -85.9214, "America/Indiana/Indianapolis"),
    ("Columbus", "Georgia", "US", 32.4610, -84.9877, "America/New_York"),
    ("Fort Worth", "Texas", "US", 32.7555, -97.3308, "America/Chicago"),
    ("Charlotte", "North Carolina", "US", 35.2271, -80.8431, "America/New_York"),
    ("Detroit", "Michigan", "US", 42.3314, -83.0458, "America/Detroit"),
    ("El Paso", "Texas", "US", 31.7619, -106.4850, "America/Denver"),
    ("Memphis", "Tennessee", "US", 35.1495, -90.0490, "America/Chicago"),
    ("Boston", "Massachusetts", "US", 42.3601, -71.0589, "America/New_York"),
    ("Nashville", "Tennessee", "US", 36.1627, -86.7816, "America/Chicago"),
    ("Baltimore", "Maryland", "US", 39.2904, -76.6122, "America/New_York"),
    ("Oklahoma City", "Oklahoma", "US", 35.4676, -97.5164, "America/Chicago"),
    ("Las Vegas", "Nevada", "US", 36.1699, -115.1398, "America/Los_Angeles"),
    ("Louisville", "Kentucky", "US", 38.2527, -85.7585, "America/Kentucky/Louisville"),
    ("Portland", "Oregon", "US", 45.5152, -122.6784, "America/Los_Angeles"),
    ("Portland", "Maine", "US", 43.6591, -70.2568, "America/New_York"),
    ("Milwaukee", "Wisconsin", "US", 43.0389, -87.9065, "America/Chicago"),
    ("Albuquerque", "New Mexico", "US", 35.0844, -106.6504, "America/Denver"),
    ("Tucson", "Arizona", "US", 32.2226, -110.9747, "America/Phoenix"),
    ("Fresno", "California", "US", 36.7378, -119.7871, "America/Los_Angeles"),
    ("Sacramento", "California", "US", 38.5816, -121.4944, "America/Los_Angeles"),
    ("Kansas City", "Missouri", "US", 39.0997, -94.5786, "America/Chicago"),
    ("Atlanta", "Georgia", "US", 33.7490, -84.3880, "America/New_York"),
    ("Denver", "Colorado", "US", 39.7392, -104.9903, "America/Denver"),
    ("Washington", "District of Columbia", "US", 38.9072, -77.0369, "America/New_York"),
    ("Miami", "Florida", "US", 25.7617, -80.1918, "America/New_York"),
    ("Tampa", "Florida", "US", 27.9506, -82.4572, "America/New_York"),
    ("Orlando", "Florida", "US", 28.5383, -81.3792, "America/New_York"),
    ("Minneapolis", "Minnesota", "US", 44.9778, -93.2650, "America/Chicago"),
    ("New Orleans", "Louisiana", "US", 29.9511, -90.0715, "America/Chicago"),
    ("Cleveland", "Ohio", "US", 41.4993, -81.6944, "America/New_York"),
    ("Cincinnati", "Ohio", "US", 39.1031, -84.5120, "America/New_York"),
    ("Pittsburgh", "Pennsylvania", "US", 40.4406, -79.9959, "America/New_York"),
    ("St. Louis", "Missouri", "US", 38.6270, -90.1994, "America/Chicago"),
    ("Indianapolis", "Indiana", "US", 39.7684, -86.1581, "America/Indiana/Indianapolis"),
    ("Raleigh", "North Carolina", "US", 35.7796, -78.6382, "America/New_York"),
    ("Omaha", "Nebraska", "US", 41.2565, -95.9345, "America/Chicago"),
    ("Mesa", "Arizona", "US", 33.4152, -111.8315, "America/Phoenix"),
    ("Long Beach", "California", "US", 33.7701, -118.1937, "America/Los_Angeles"),
    ("Oakland", "California", "US", 37.8044, -122.2712, "America/Los_Angeles"),
    ("Anaheim", "California", "US", 33.8366, -117.9143, "America/Los_Angeles"),
    ("Santa Ana", "California", "US", 33.7455, -117.8677, "America/Los_Angeles"),
    ("Riverside", "California", "US", 33.9806, -117.3755, "America/Los_Angeles"),
    ("Stockton", "California", "US", 37.9577, -121.2908, "America/Los_Angeles"),
    ("Bakersfield", "California", "US", 35.3733, -119.0187, "America/Los_Angeles"),
    ("Colorado Springs", "Colorado", "US", 38.8339, -104.8214, "America/Denver"),
    ("Aurora", "Colorado", "US", 39.7294, -104.8319, "America/Denver"),
    ("Aurora", "Illinois", "US", 41.7606, -88.3201, "America/Chicago"),
    ("Tulsa", "Oklahoma", "US", 36.1540, -95.9928, "America/Chicago"),
    ("Wichita", "Kansas", "US", 37.6872, -97.3301, "America/Chicago"),
    ("Salt Lake City", "Utah", "US", 40.7608, -111.8910, "America/Denver"),
    ("Henderson", "Nevada", "US", 36.0395, -114.9817, "America/Los_Angeles"),
    ("Reno", "Nevada", "US", 39.5296, -119.8138, "America/Los_Angeles"),
    ("Newark", "New Jersey", "US", 40.7357, -74.1724, "America/New_York"),
    ("Newark", "Delaware", "US", 39.6837, -75.7497, "America/New_York"),
    ("Jersey City", "New Jersey", "US", 40.7178, -74.0431, "America/New_York"),
    ("Buffalo", "New York", "US", 42.8864, -78.8784, "America/New_York"),
    ("Rochester", "New York", "US", 43.1566, -77.6088, "America/New_York"),
    ("Rochester", "Minnesota", "US", 44.0121, -92.4802, "America/Chicago"),
    ("Syracuse", "New York", "US", 43.0481, -76.1474, "America/New_York"),
    ("Albany", "New York", "US", 42.6526, -73.7562, "America/New_York"),
    ("Springfield", "Illinois", "US", 39.7817, -89.6501, "America/Chicago"),
    ("Springfield", "Missouri", "US", 37.2090, -93.2923, "America/Chicago"),
    ("Springfield", "Ohio", "US", 39.9242, -83.8088, "America/New_York"),
    ("Springfield", "Oregon", "US", 44.0462, -123.0220, "America/Los_Angeles"),
    ("Springfield", "Virginia", "US", 38.7893, -77.1872, "America/New_York"),
    ("Springfield", "Massachusetts", "US", 42.1015, -72.5898, "America/New_York"),
    ("Richmond", "Virginia", "US", 37.5407, -77.4360, "America/New_York"),
    ("Richmond", "California", "US", 37.9358, -122.3477, "America/Los_Angeles"),
    ("Richmond", "Kentucky", "US", 37.7479, -84.2947, "America/New_York"),
    ("Richmond", "Indiana", "US", 39.8289, -84.8902, "America/Indiana/Indianapolis"),
    ("Columbia", "South Carolina", "US", 34.0007, -81.0348, "America/New_York"),
    ("Columbia", "Missouri", "US", 38.9517, -92.3341, "America/Chicago"),
    ("Columbia", "Maryland", "US", 39.2037, -76.8610, "America/New_York"),
    ("Columbia", "Tennessee", "US", 35.6151, -87.0353, "America/Chicago"),
    ("Jackson", "Mississippi", "US", 32.2988, -90.1848, "America/Chicago"),
    ("Jackson", "Tennessee", "US", 35.6145, -88.8139, "America/Chicago"),
    ("Jackson", "Michigan", "US", 42.2459, -84.4013, "America/Detroit"),
    ("Akron", "Ohio", "US", 41.0814, -81.5190, "America/New_York"),
    ("Toledo", "Ohio", "US", 41.6528, -83.5379, "America/New_York"),
    ("Dayton", "Ohio", "US", 39.7589, -84.1916, "America/New_York"),
    ("Knoxville", "Tennessee", "US", 35.9606, -83.9207, "America/New_York"),
    ("Providence", "Rhode Island", "US", 41.8240, -71.4128, "America/New_York"),
    ("Hartford", "Connecticut", "US", 41.7658, -72.6734, "America/New_York"),
    ("Boise", "Idaho", "US", 43.6150, -116.2023, "America/Boise"),
    ("Des Moines", "Iowa", "US", 41.5868, -93.6250, "America/Chicago"),
    ("Little Rock", "Arkansas", "US", 34.7465, -92.2896, "America/Chicago"),
    ("Baton Rouge", "Louisiana", "US", 30.4515, -91.1871, "America/Chicago"),
    ("Montgomery", "Alabama", "US", 32.3792, -86.3077, "America/Chicago"),
    ("Huntsville", "Alabama", "US", 34.7304, -86.5861, "America/Chicago"),
    ("Tallahassee", "Florida", "US", 30.4383, -84.2807, "America/New_York"),
    ("St. Petersburg", "Florida", "US", 27.7676, -82.6403, "America/New_York"),
    ("Savannah", "Georgia", "US", 32.0809, -81.0912, "America/New_York"),
    ("Charleston", "South Carolina", "US", 32.7765, -79.9311, "America/New_York"),
    ("Durham", "North Carolina", "US", 35.9940, -78.8986, "America/New_York"),
    ("Greensboro", "North Carolina", "US", 36.0726, -79.7920, "America/New_York"),
    ("Arlington", "Texas", "US", 32.7357, -97.1081, "America/Chicago"),

    ("Arlington", "Virginia", "US", 38.8816, -77.0910, "America/New_York"),
    ("Fort Lauderdale", "Florida", "US", 26.1224, -80.1373, "America/New_York"),
    ("Wilmington", "Delaware", "US", 39.7447, -75.5484, "America/New_York"),
    ("Wilmington", "North Carolina", "US", 34.2257, -77.9447, "America/New_York"),
    ("Burlington", "Vermont", "US", 44.4759, -73.2121, "America/New_York"),
    ("Burlington", "North Carolina", "US", 36.0957, -79.4378, "America/New_York"),
    ("Lancaster", "Pennsylvania", "US", 40.0379, -76.3055, "America/New_York"),
    ("Lancaster", "California", "US", 34.6868, -118.1542, "America/Los_Angeles"),
    ("Plano", "Texas", "US", 33.0198, -96.6989, "America/Chicago"),
    ("Irving", "Texas", "US", 32.8140, -96.9489, "America/Chicago"),
    ("Lubbock", "Texas", "US", 33.5779, -101.8552, "America/Chicago"),
    ("Corpus Christi", "Texas", "US", 27.8006, -97.3964, "America/Chicago"),
    ("Scottsdale", "Arizona", "US", 33.4942, -111.9261, "America/Phoenix"),
    ("Chandler", "Arizona", "US", 33.3062, -111.8413, "America/Phoenix"),
    ("Gilbert", "Arizona", "US", 33.3528, -111.7890, "America/Phoenix"),
    ("Glendale", "Arizona", "US", 33.5387, -112.1860, "America/Phoenix"),
    ("Glendale", "California", "US", 34.1425, -118.2551, "America/Los_Angeles"),
    ("Pasadena", "California", "US", 34.1478, -118.1445, "America/Los_Angeles"),
    ("Pasadena", "Texas", "US", 29.6911, -95.2091, "America/Chicago"),
    ("Spokane", "Washington", "US", 47.6588, -117.4260, "America/Los_Angeles"),
    ("Tacoma", "Washington", "US", 47.2529, -122.4443, "America/Los_Angeles"),
    ("Grand Rapids", "Michigan", "US", 42.9634, -85.6681, "America/Detroit"),
    ("Fort Wayne", "Indiana", "US", 41.0793, -85.1394, "America/Indiana/Indianapolis"),
    ("Madison", "Wisconsin", "US", 43.0731, -89.4012, "America/Chicago"),
    ("Lincoln", "Nebraska", "US", 40.8136, -96.7026, "America/Chicago"),
    ("Fargo", "North Dakota", "US", 46.8772, -96.7898, "America/Chicago"),
    ("Sioux Falls", "South Dakota", "US", 43.5460, -96.7313, "America/Chicago"),
    ("Cheyenne", "Wyoming", "US", 41.1400, -104.8202, "America/Denver"),
    ("Billings", "Montana", "US", 45.7833, -108.5007, "America/Denver"),
    ("Honolulu", "Hawaii", "US", 21.3069, -157.8583, "Pacific/Honolulu"),
    ("Anchorage", "Alaska", "US", 61.2181, -149.9003, "America/Anchorage"),
    ("Lexington", "Kentucky", "US", 38.0406, -84.5037, "America/New_York"),
    ("Concord", "California", "US", 37.9780, -122.0311, "America/Los_Angeles"),
    ("Concord", "North Carolina", "US", 35.4088, -80.5795, "America/New_York"),
    ("Concord", "New Hampshire", "US", 43.2081, -71.5376, "America/New_York"),
    ("Lafayette", "Louisiana", "US", 30.2241, -92.0198, "America/Chicago"),
    ("Lafayette", "Indiana", "US", 40.4167, -86.8753, "America/Indiana/Indianapolis"),
    ("Fayetteville", "North Carolina", "US", 35.0527, -78.8784, "America/New_York"),
    ("Fayetteville", "Arkansas", "US", 36.0626, -94.1574, "America/Chicago"),
    ("Decatur", "Illinois", "US", 39.8403, -88.9548, "America/Chicago"),
    ("Decatur", "Alabama", "US", 34.6059, -86.9833, "America/Chicago"),
    ("Lakewood", "Colorado", "US", 39.7047, -105.0814, "America/Denver"),
    ("Lakewood", "Ohio", "US", 41.4820, -81.7982, "America/New_York"),
    ("Lakewood", "New Jersey", "US", 40.0979, -74.2176, "America/New_York"),
    ("Lakewood", "California", "US", 33.8536, -118.1340, "America/Los_Angeles"),
    ("Salem", "Oregon", "US", 44.9429, -123.0351, "America/Los_Angeles"),
    ("Salem", "Virginia", "US", 37.2935, -80.0548, "America/New_York"),
    ("Salem", "Massachusetts", "US", 42.5195, -70.8967, "America/New_York"),
    ("Yonkers", "New York", "US", 40.9312, -73.8987, "America/New_York"),
    ("Hempstead", "New York", "US", 40.7062, -73.6187, "America/New_York"),
    ("New Rochelle", "New York", "US", 40.9115, -73.7824, "America/New_York"),
    ("Trenton", "New Jersey", "US", 40.2171, -74.7429, "America/New_York"),
    ("Paterson", "New Jersey", "US", 40.9168, -74.1718, "America/New_York"),
    ("Norfolk", "Virginia", "US", 36.8508, -76.2859, "America/New_York"),
    ("Virginia Beach", "Virginia", "US", 36.8529, -75.9780, "America/New_York"),
    ("Chesapeake", "Virginia", "US", 36.7682, -76.2875, "America/New_York"),
    ("Alexandria", "Virginia", "US", 38.8048, -77.0469, "America/New_York"),
    ("Alexandria", "Louisiana", "US", 31.3113, -92.4451, "America/Chicago"),
    ("Santa Barbara", "California", "US", 34.4208, -119.6982, "America/Los_Angeles"),
    ("Irvine", "California", "US", 33.6846, -117.8265, "America/Los_Angeles"),
    ("Fremont", "California", "US", 37.5485, -121.9886, "America/Los_Angeles"),
    ("Huntington Beach", "California", "US", 33.6595, -117.9988, "America/Los_Angeles"),
    ("Modesto", "California", "US", 37.6391, -120.9969, "America/Los_Angeles"),
    ("Chula Vista", "California", "US", 32.6401, -117.0842, "America/Los_Angeles"),
    ("Laredo", "Texas", "US", 27.5306, -99.4803, "America/Chicago"),
    ("Brownsville", "Texas", "US", 25.9017, -97.4975, "America/Chicago"),
    ("Garland", "Texas", "US", 32.9126, -96.6389, "America/Chicago"),
    ("Amarillo", "Texas", "US", 35.2220, -101.8313, "America/Chicago"),
    ("Shreveport", "Louisiana", "US", 32.5252, -93.7502, "America/Chicago"),
    ("Mobile", "Alabama", "US", 30.6954, -88.0399, "America/Chicago"),
    ("Birmingham", "Alabama", "US", 33.5186, -86.8104, "America/Chicago"),
    ("Chattanooga", "Tennessee", "US", 35.0456, -85.3097, "America/New_York"),
    ("Clarksville", "Tennessee", "US", 36.5298, -87.3595, "America/Chicago"),
    ("Winston-Salem", "North Carolina", "US", 36.0999, -80.2442, "America/New_York"),
    ("Cary", "North Carolina", "US", 35.7915, -78.7811, "America/New_York"),
    ("Rialto", "California", "US", 34.1064, -117.3703, "America/Los_Angeles"),
    ("Oceanside", "California", "US", 33.1959, -117.3795, "America/Los_Angeles"),
    ("Roseville", "California", "US", 38.7521, -121.2880, "America/Los_Angeles"),
    ("Sunnyvale", "California", "US", 37.3688, -122.0363, "America/Los_Angeles"),
    ("Santa Clara", "California", "US", 37.3541, -121.9552, "America/Los_Angeles"),
    ("Bellevue", "Washington", "US", 47.6101, -122.2015, "America/Los_Angeles"),
    ("Kent", "Washington", "US", 47.3809, -122.2348, "America/Los_Angeles"),
    ("Everett", "Washington", "US", 47.9790, -122.2021, "America/Los_Angeles"),
    ("Dover", "Delaware", "US", 39.1582, -75.5244, "America/New_York"),
    ("Smyrna", "Tennessee", "US", 35.9828, -86.5186, "America/Chicago"),
    ("Provo", "Utah", "US", 40.2338, -111.6585, "America/Denver"),
    ("West Valley City", "Utah", "US", 40.6916, -112.0011, "America/Denver"),
    ("Naperville", "Illinois", "US", 41.7508, -88.1535, "America/Chicago"),
    ("Rockford", "Illinois", "US", 42.2711, -89.0940, "America/Chicago"),
    ("Peoria", "Illinois", "US", 40.6936, -89.5890, "America/Chicago"),
    ("Peoria", "Arizona", "US", 33.5806, -112.2374, "America/Phoenix"),
    ("Ann Arbor", "Michigan", "US", 42.2808, -83.7430, "America/Detroit"),
    ("Lansing", "Michigan", "US", 42.7325, -84.5555, "America/Detroit"),
    ("Green Bay", "Wisconsin", "US", 44.5133, -88.0133, "America/Chicago"),
    ("St. Paul", "Minnesota", "US", 44.9537, -93.0900, "America/Chicago"),
    ("Overland Park", "Kansas", "US", 38.9822, -94.6708, "America/Chicago"),
    ("Evansville", "Indiana", "US", 37.9716, -87.5711, "America/Chicago"),
    ("South Bend", "Indiana", "US", 41.6764, -86.2520, "America/Indiana/Indianapolis"),
    ("Augusta", "Georgia", "US", 33.4735, -82.0105, "America/New_York"),
    ("Macon", "Georgia", "US", 32.8407, -83.6324, "America/New_York"),
    ("Athens", "Georgia", "US", 33.9519, -83.3576, "America/New_York"),
    ("Hollywood", "Florida", "US", 26.0112, -80.1495, "America/New_York"),
    ("Pembroke Pines", "Florida", "US", 26.0078, -80.2963, "America/New_York"),
    ("Hialeah", "Florida", "US", 25.8576, -80.2781, "America/New_York"),
    ("Coral Springs", "Florida", "US", 26.2712, -80.2706, "America/New_York"),
    ("Sarasota", "Florida", "US", 27.3364, -82.5307, "America/New_York"),
    ("Manchester", "New Hampshire", "US", 42.9956, -71.4548, "America/New_York"),
    ("New Haven", "Connecticut", "US", 41.3083, -72.9279, "America/New_York"),
    ("Stamford", "Connecticut", "US", 41.0534, -73.5387, "America/New_York"),
    ("Lowell", "Massachusetts", "US", 42.6334, -71.3162, "America/New_York"),
    ("Worcester", "Massachusetts", "US", 42.2626, -71.8023, "America/New_York"),
    ("Cambridge", "Massachusetts", "US", 42.3736, -71.1097, "America/New_York"),
    ("Allentown", "Pennsylvania", "US", 40.6084, -75.4902, "America/New_York"),
    ("Erie", "Pennsylvania", "US", 42.1292, -80.0851, "America/New_York"),
    ("Harrisburg", "Pennsylvania", "US", 40.2732, -76.8867, "America/New_York"),
    ("Morgantown", "West Virginia", "US", 39.6295, -79.9559, "America/New_York"),
    ("Bangor", "Maine", "US", 44.8016, -68.7712, "America/New_York"),
    # --- Europe ---
    ("Paris", "Île-de-France", "FR", 48.8566, 2.3522, "Europe/Paris"),
    ("Lyon", "Auvergne-Rhône-Alpes", "FR", 45.7640, 4.8357, "Europe/Paris"),
    ("Marseille", "Provence-Alpes-Côte d'Azur", "FR", 43.2965, 5.3698, "Europe/Paris"),
    ("Toulouse", "Occitanie", "FR", 43.6047, 1.4442, "Europe/Paris"),
    ("Nice", "Provence-Alpes-Côte d'Azur", "FR", 43.7102, 7.2620, "Europe/Paris"),
    ("Nantes", "Pays de la Loire", "FR", 47.2184, -1.5536, "Europe/Paris"),
    ("Bordeaux", "Nouvelle-Aquitaine", "FR", 44.8378, -0.5792, "Europe/Paris"),
    ("Lille", "Hauts-de-France", "FR", 50.6292, 3.0573, "Europe/Paris"),
    ("Strasbourg", "Grand Est", "FR", 48.5734, 7.7521, "Europe/Paris"),
    ("London", "England", "GB", 51.5072, -0.1276, "Europe/London"),
    ("Manchester", "England", "GB", 53.4808, -2.2426, "Europe/London"),
    ("Birmingham", "England", "GB", 52.4862, -1.8904, "Europe/London"),
    ("Edinburgh", "Scotland", "GB", 55.9533, -3.1883, "Europe/London"),
    ("Glasgow", "Scotland", "GB", 55.8642, -4.2518, "Europe/London"),
    ("Bucharest", "Bucharest", "RO", 44.4268, 26.1025, "Europe/Bucharest"),
    ("Cluj-Napoca", "Cluj", "RO", 46.7712, 23.6236, "Europe/Bucharest"),
    ("Timișoara", "Timiș", "RO", 45.7489, 21.2087, "Europe/Bucharest"),
    ("Iași", "Iași", "RO", 47.1585, 27.6014, "Europe/Bucharest"),
    ("Berlin", "Berlin", "DE", 52.5200, 13.4050, "Europe/Berlin"),
    ("Munich", "Bavaria", "DE", 48.1351, 11.5820, "Europe/Berlin"),
    ("Frankfurt", "Hesse", "DE", 50.1109, 8.6821, "Europe/Berlin"),
    ("Hamburg", "Hamburg", "DE", 53.5511, 9.9937, "Europe/Berlin"),
    ("Madrid", "Madrid", "ES", 40.4168, -3.7038, "Europe/Madrid"),
    ("Barcelona", "Catalonia", "ES", 41.3874, 2.1686, "Europe/Madrid"),
    ("Lisbon", "Lisbon", "PT", 38.7223, -9.1393, "Europe/Lisbon"),
    ("Rome", "Lazio", "IT", 41.9028, 12.4964, "Europe/Rome"),
    ("Milan", "Lombardy", "IT", 45.4642, 9.1900, "Europe/Rome"),
    ("Brussels", "Brussels", "BE", 50.8503, 4.3517, "Europe/Brussels"),
    ("Amsterdam", "North Holland", "NL", 52.3676, 4.9041, "Europe/Amsterdam"),
    ("Rotterdam", "South Holland", "NL", 51.9244, 4.4777, "Europe/Amsterdam"),
    ("Zurich", "Zurich", "CH", 47.3769, 8.5417, "Europe/Zurich"),
    ("Geneva", "Geneva", "CH", 46.2044, 6.1432, "Europe/Zurich"),
    ("Vienna", "Vienna", "AT", 48.2082, 16.3738, "Europe/Vienna"),
    ("Warsaw", "Masovian", "PL", 52.2297, 21.0122, "Europe/Warsaw"),
    ("Prague", "Prague", "CZ", 50.0755, 14.4378, "Europe/Prague"),
    ("Stockholm", "Stockholm", "SE", 59.3293, 18.0686, "Europe/Stockholm"),
    ("Oslo", "Oslo", "NO", 59.9139, 10.7522, "Europe/Oslo"),
    ("Copenhagen", "Capital Region", "DK", 55.6761, 12.5683, "Europe/Copenhagen"),
    ("Helsinki", "Uusimaa", "FI", 60.1699, 24.9384, "Europe/Helsinki"),
    ("Dublin", "Leinster", "IE", 53.3498, -6.2603, "Europe/Dublin"),
    ("Athens", "Attica", "GR", 37.9838, 23.7275, "Europe/Athens"),
    ("Istanbul", "Istanbul", "TR", 41.0082, 28.9784, "Europe/Istanbul"),
    ("Kyiv", "Kyiv", "UA", 50.4501, 30.5234, "Europe/Kyiv"),
    # --- Latin America ---
    ("Mexico City", "CDMX", "MX", 19.4326, -99.1332, "America/Mexico_City"),
    ("Guadalajara", "Jalisco", "MX", 20.6597, -103.3496, "America/Mexico_City"),
    ("Monterrey", "Nuevo León", "MX", 25.6866, -100.3161, "America/Monterrey"),
    ("São Paulo", "São Paulo", "BR", -23.5505, -46.6333, "America/Sao_Paulo"),
    ("Rio de Janeiro", "Rio de Janeiro", "BR", -22.9068, -43.1729, "America/Sao_Paulo"),
    ("Brasília", "Distrito Federal", "BR", -15.7975, -47.8919, "America/Sao_Paulo"),
    ("Curitiba", "Paraná", "BR", -25.4284, -49.2733, "America/Sao_Paulo"),
    ("Buenos Aires", "Buenos Aires", "AR", -34.6037, -58.3816, "America/Argentina/Buenos_Aires"),
    ("Santiago", "Santiago Metropolitan", "CL", -33.4489, -70.6693, "America/Santiago"),
    ("Bogotá", "Cundinamarca", "CO", 4.7110, -74.0721, "America/Bogota"),
    ("Medellín", "Antioquia", "CO", 6.2442, -75.5812, "America/Bogota"),
    ("Lima", "Lima", "PE", -12.0464, -77.0428, "America/Lima"),
    ("Quito", "Pichincha", "EC", -0.1807, -78.4678, "America/Guayaquil"),
    ("Montevideo", "Montevideo", "UY", -34.9011, -56.1645, "America/Montevideo"),
    # --- Africa ---
    ("Johannesburg", "Gauteng", "ZA", -26.2041, 28.0473, "Africa/Johannesburg"),
    ("Cape Town", "Western Cape", "ZA", -33.9249, 18.4241, "Africa/Johannesburg"),
    ("Durban", "KwaZulu-Natal", "ZA", -29.8587, 31.0218, "Africa/Johannesburg"),

    ("Pretoria", "Gauteng", "ZA", -25.7479, 28.2293, "Africa/Johannesburg"),
    ("Cairo", "Cairo", "EG", 30.0444, 31.2357, "Africa/Cairo"),
    ("Casablanca", "Casablanca-Settat", "MA", 33.5731, -7.5898, "Africa/Casablanca"),
    ("Rabat", "Rabat-Salé-Kénitra", "MA", 34.0209, -6.8416, "Africa/Casablanca"),
    ("Algiers", "Algiers", "DZ", 36.7538, 3.0588, "Africa/Algiers"),
    ("Tunis", "Tunis", "TN", 36.8065, 10.1815, "Africa/Tunis"),
    ("Lagos", "Lagos", "NG", 6.5244, 3.3792, "Africa/Lagos"),
    ("Nairobi", "Nairobi", "KE", -1.2921, 36.8219, "Africa/Nairobi"),
    ("Addis Ababa", "Addis Ababa", "ET", 9.0320, 38.7469, "Africa/Addis_Ababa"),
    ("Accra", "Greater Accra", "GH", 5.6037, -0.1870, "Africa/Accra"),
    ("Dakar", "Dakar", "SN", 14.7167, -17.4677, "Africa/Dakar"),
    ("Abidjan", "Lagunes", "CI", 5.3600, -4.0083, "Africa/Abidjan"),
    # --- Oceania ---
    ("Sydney", "New South Wales", "AU", -33.8688, 151.2093, "Australia/Sydney"),
    ("Melbourne", "Victoria", "AU", -37.8136, 144.9631, "Australia/Melbourne"),
    ("Brisbane", "Queensland", "AU", -27.4705, 153.0260, "Australia/Brisbane"),
    ("Perth", "Western Australia", "AU", -31.9523, 115.8613, "Australia/Perth"),
    ("Adelaide", "South Australia", "AU", -34.9285, 138.6007, "Australia/Adelaide"),
    ("Canberra", "ACT", "AU", -35.2809, 149.1300, "Australia/Sydney"),
    ("Auckland", "Auckland", "NZ", -36.8485, 174.7633, "Pacific/Auckland"),
    ("Wellington", "Wellington", "NZ", -41.2865, 174.7762, "Pacific/Auckland"),
    ("Christchurch", "Canterbury", "NZ", -43.5321, 172.6362, "Pacific/Auckland"),
)

_CITY_NAME_ALIASES: dict[str, str] = {
    "londres": "london",
    "bucarest": "bucharest",
    "pekin": "beijing",
    "peking": "beijing",
    "canton": "guangzhou",
    "doubai": "dubai",
    "le caire": "cairo",
    "alger": "algiers",
    "le cap": "cape town",
    "cape town": "cape town",
    "singapour": "singapore",
    "lisbonne": "lisbon",
    "barcelone": "barcelona",
    "bruxelles": "brussels",
    "geneve": "geneva",
    "vienne": "vienna",
    "varsovie": "warsaw",
    "copenhague": "copenhagen",
    "athenes": "athens",
    "kiev": "kyiv",
    "new york": "new york city",
    "nyc": "new york city",
    "st louis": "st. louis",
    "saint louis": "st. louis",
    "saint paul": "st. paul",
    "st paul": "st. paul",
    "st petersburg": "st. petersburg",
    "washington dc": "washington",
    "washington d c": "washington",
    "mexico": "mexico city",
    "cdmx": "mexico city",
    "montreal": "montreal",
    "quebec city": "quebec",
    "ville de quebec": "quebec",
}

# US state centroids & timezones for Superstore-utf8.csv towns not listed individually.
_US_STATES: dict[str, tuple[str, float, float, str]] = {
    "alabama": ("Alabama", 32.8067, -86.7911, "America/Chicago"),
    "alaska": ("Alaska", 61.3707, -152.4044, "America/Anchorage"),
    "arizona": ("Arizona", 33.7298, -111.4312, "America/Phoenix"),
    "arkansas": ("Arkansas", 34.9697, -92.3731, "America/Chicago"),
    "california": ("California", 36.1162, -119.6816, "America/Los_Angeles"),
    "colorado": ("Colorado", 39.0598, -105.3111, "America/Denver"),
    "connecticut": ("Connecticut", 41.5978, -72.7554, "America/New_York"),
    "delaware": ("Delaware", 39.3185, -75.5071, "America/New_York"),
    "district of columbia": ("District of Columbia", 38.8974, -77.0268, "America/New_York"),
    "florida": ("Florida", 27.7663, -81.6868, "America/New_York"),
    "georgia": ("Georgia", 33.0406, -83.6431, "America/New_York"),
    "hawaii": ("Hawaii", 21.0943, -157.4983, "Pacific/Honolulu"),
    "idaho": ("Idaho", 44.2405, -114.4788, "America/Boise"),
    "illinois": ("Illinois", 40.3495, -88.9861, "America/Chicago"),
    "indiana": ("Indiana", 39.8494, -86.2583, "America/Indiana/Indianapolis"),
    "iowa": ("Iowa", 42.0115, -93.2105, "America/Chicago"),
    "kansas": ("Kansas", 38.5266, -96.7265, "America/Chicago"),
    "kentucky": ("Kentucky", 37.6681, -84.6701, "America/New_York"),
    "louisiana": ("Louisiana", 31.1695, -91.8678, "America/Chicago"),
    "maine": ("Maine", 44.6939, -69.3819, "America/New_York"),
    "maryland": ("Maryland", 39.0639, -76.8021, "America/New_York"),
    "massachusetts": ("Massachusetts", 42.2302, -71.5301, "America/New_York"),
    "michigan": ("Michigan", 43.3266, -84.5361, "America/Detroit"),
    "minnesota": ("Minnesota", 45.6945, -93.9002, "America/Chicago"),
    "mississippi": ("Mississippi", 32.7416, -89.6787, "America/Chicago"),
    "missouri": ("Missouri", 38.4561, -92.2884, "America/Chicago"),
    "montana": ("Montana", 46.9219, -110.4544, "America/Denver"),
    "nebraska": ("Nebraska", 41.1254, -98.2681, "America/Chicago"),
    "nevada": ("Nevada", 38.3135, -117.0554, "America/Los_Angeles"),
    "new hampshire": ("New Hampshire", 43.4525, -71.5639, "America/New_York"),
    "new jersey": ("New Jersey", 40.2989, -74.5210, "America/New_York"),
    "new mexico": ("New Mexico", 34.8405, -106.2485, "America/Denver"),
    "new york": ("New York", 42.1657, -74.9481, "America/New_York"),
    "north carolina": ("North Carolina", 35.6301, -79.8064, "America/New_York"),
    "north dakota": ("North Dakota", 47.5289, -99.7840, "America/Chicago"),
    "ohio": ("Ohio", 40.3888, -82.7649, "America/New_York"),
    "oklahoma": ("Oklahoma", 35.5653, -96.9289, "America/Chicago"),
    "oregon": ("Oregon", 44.5720, -122.0709, "America/Los_Angeles"),
    "pennsylvania": ("Pennsylvania", 40.5908, -77.2098, "America/New_York"),
    "rhode island": ("Rhode Island", 41.6809, -71.5118, "America/New_York"),
    "south carolina": ("South Carolina", 33.8569, -80.9450, "America/New_York"),
    "south dakota": ("South Dakota", 44.2998, -99.4388, "America/Chicago"),
    "tennessee": ("Tennessee", 35.7478, -86.6923, "America/Chicago"),
    "texas": ("Texas", 31.0545, -97.5635, "America/Chicago"),
    "utah": ("Utah", 40.1500, -111.8624, "America/Denver"),
    "vermont": ("Vermont", 44.0459, -72.7107, "America/New_York"),
    "virginia": ("Virginia", 37.7693, -78.1700, "America/New_York"),
    "washington": ("Washington", 47.4009, -121.4905, "America/Los_Angeles"),
    "west virginia": ("West Virginia", 38.4912, -80.9545, "America/New_York"),
    "wisconsin": ("Wisconsin", 44.2685, -89.6165, "America/Chicago"),
    "wyoming": ("Wyoming", 42.7559, -107.3025, "America/Denver"),
}

_US_STATE_ABBR: dict[str, str] = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california",
    "co": "colorado", "ct": "connecticut", "de": "delaware", "dc": "district of columbia",
    "fl": "florida", "ga": "georgia", "hi": "hawaii", "id": "idaho", "il": "illinois",
    "in": "indiana", "ia": "iowa", "ks": "kansas", "ky": "kentucky", "la": "louisiana",
    "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan", "mn": "minnesota",
    "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
    "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york",
    "nc": "north carolina", "nd": "north dakota", "oh": "ohio", "ok": "oklahoma",
    "or": "oregon", "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina",
    "sd": "south dakota", "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont",
    "va": "virginia", "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming",
}

_CA_PROVINCE_ABBR: dict[str, str] = {
    "qc": "quebec", "on": "ontario", "bc": "british columbia", "ab": "alberta",
    "mb": "manitoba", "sk": "saskatchewan", "ns": "nova scotia", "nb": "new brunswick",
    "pe": "prince edward island", "nl": "newfoundland and labrador",
}

# Coarse country bounding boxes used ONLY when no known city is within proximity.
# Format: (min_lat, max_lat, min_lng, max_lng, country_code, region_hint)
_COUNTRY_BOXES: tuple[tuple[float, float, float, float, str, str | None], ...] = (
    # Specific region: Jilin province, China
    (40.8, 46.4, 121.6, 131.4, "CN", "Jilin"),
    # China mainland
    (18.0, 53.6, 73.5, 135.1, "CN", None),
    # Japan
    (24.0, 46.0, 122.9, 146.0, "JP", None),
    # South Korea
    (33.0, 38.7, 124.5, 130.0, "KR", None),
    # Singapore
    (1.15, 1.50, 103.55, 104.10, "SG", "Singapore"),
    # Australia
    (-44.0, -10.5, 112.5, 154.5, "AU", None),
    # New Zealand
    (-47.5, -34.0, 166.0, 179.0, "NZ", None),
    # UAE
    (22.5, 26.2, 51.5, 56.5, "AE", None),
    # South Africa
    (-35.0, -22.0, 16.3, 33.0, "ZA", None),
    # Romania
    (43.6, 48.3, 20.2, 29.7, "RO", None),
    # France (metropolitan)
    (41.3, 51.1, -5.2, 9.6, "FR", None),
    # UK
    (49.8, 60.9, -8.6, 1.8, "GB", None),
    # Germany
    (47.2, 55.1, 5.8, 15.1, "DE", None),
    # Spain
    (35.9, 43.8, -9.4, 3.4, "ES", None),
    # Italy
    (36.6, 47.1, 6.6, 18.6, "IT", None),
    # Brazil
    (-33.8, 5.3, -74.0, -34.7, "BR", None),
    # Argentina
    (-55.2, -21.7, -73.6, -53.6, "AR", None),
    # Continental US (before Canada so southern US states match US first)
    (24.5, 49.0, -125.0, -66.9, "US", None),
    # Canada
    (41.7, 83.2, -141.0, -52.6, "CA", None),
    # India
    (6.7, 35.6, 68.1, 97.4, "IN", None),
    # Mexico

    (14.5, 32.7, -118.4, -86.7, "MX", None),
)

_BY_CITY: dict[str, list[tuple[str, str, str, float, float, str]]] = {}
for _entry in _CITY_ENTRIES:
    _BY_CITY.setdefault(_norm(_entry[0]), []).append(_entry)


def _country_code_from_text(country: str | None) -> str | None:
    norm = _norm(country)
    if not norm:
        return None
    if norm in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[norm]
    upper = norm.upper()
    if upper in _COUNTRY_INFO:
        return upper
    return None


def country_label_fr(code_or_name: str | None) -> str:
    code = _country_code_from_text(code_or_name)
    if code and code in _COUNTRY_INFO:
        return _COUNTRY_INFO[code][0]
    cleaned = str(code_or_name or "").strip()
    return cleaned if cleaned else UNKNOWN_LOCATION_LABEL


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def resolve_coordinates(latitude: float, longitude: float) -> ResolvedGeo | None:
    """Resolve real lat/lng to a verified city/region/country & IANA timezone."""
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return None
    if abs(lat) < 1e-6 and abs(lng) < 1e-6:
        return None

    # 1. Nearest verified city hub within 140 km
    best: tuple[float, tuple[str, str, str, float, float, str]] | None = None
    for entry in _CITY_ENTRIES:
        dist = _haversine_km(lat, lng, entry[3], entry[4])
        if dist <= 140.0 and (best is None or dist < best[0]):
            best = (dist, entry)

    if best is not None:
        city_name, region_name, cc, _clat, _clng, tz = best[1]
        country_fr, continent, _default_tz = _COUNTRY_INFO[cc]
        return ResolvedGeo(
            latitude=lat,
            longitude=lng,
            country=country_fr,
            country_code=cc,
            region=region_name,
            city=city_name,
            continent=continent,
            timezone=tz,
            precision="stored_coordinates_verified",
            source="avenqo_verified_gazetteer",
        )

    # 2. Coarse country/region bounding box fallback (no invented city!)
    for min_lat, max_lat, min_lng, max_lng, cc, region_hint in _COUNTRY_BOXES:
        if min_lat <= lat <= max_lat and min_lng <= lng <= max_lng:
            country_fr, continent, tz = _COUNTRY_INFO[cc]
            return ResolvedGeo(
                latitude=lat,
                longitude=lng,
                country=country_fr,
                country_code=cc,
                region=region_hint,
                city=None,
                continent=continent,
                timezone=tz,
                precision="country_bounds_verified",
                source="avenqo_verified_gazetteer",
            )

    return None


@dataclass(frozen=True, slots=True)
class StoredCoordinateLocation:
    """A real source coordinate whose locality is not verified by the gazetteer."""
    latitude: float
    longitude: float
    country: str
    country_code: str
    region: str | None
    city: str | None
    continent: str | None = None
    timezone: str | None = None
    precision: str = "source_coordinates_unresolved"
    source: str = "source_coordinates"


def preserve_stored_coordinates(
    latitude: float, longitude: float, *, city: str | None = None,
    region: str | None = None, country: str | None = None,
) -> StoredCoordinateLocation:
    """Preserve a valid coordinate even outside the offline city gazetteer.

    Source labels are not reverse-geocoding evidence. Never infer a timezone,
    city, region or continent from the tenant's headquarters.
    """
    if not (math.isfinite(latitude) and math.isfinite(longitude)
            and -90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("invalid_stored_coordinates")
    clean_country = (country or "").strip()[:200]
    code = _country_code_from_text(clean_country) or ""
    return StoredCoordinateLocation(
        latitude=latitude, longitude=longitude,
        country=clean_country or UNKNOWN_LOCATION_LABEL,
        country_code=code, city=(city or "").strip()[:200] or None,
        region=(region or "").strip()[:200] or None,
    )


def resolve_place(
    city: str | None,
    region: str | None = None,
    country: str | None = None,
) -> ResolvedGeo | None:
    """Resolve a city/region/country tuple to verified coordinates & IANA timezone."""
    norm_city = _norm(city)
    norm_city = _CITY_NAME_ALIASES.get(norm_city, norm_city)
    norm_region = _norm(region)
    if norm_region in _US_STATE_ABBR:
        norm_region = _US_STATE_ABBR[norm_region]
    elif norm_region in _CA_PROVINCE_ABBR:
        norm_region = _CA_PROVINCE_ABBR[norm_region]
    country_code = _country_code_from_text(country)

    if norm_city:
        candidates = _BY_CITY.get(norm_city)
        if not candidates:
            # Handle dotted/punctuation differences like "st. louis" -> "st louis"
            candidates = _BY_CITY.get(_norm(norm_city))
        if candidates:
            filtered = list(candidates)
            if country_code:
                by_country = [c for c in filtered if c[2] == country_code]
                if by_country:
                    filtered = by_country
            if norm_region:
                by_region = [c for c in filtered if _norm(c[1]) == norm_region]
                if by_region:
                    filtered = by_region
                else:
                    # Region was explicitly provided (e.g. Henderson, Kentucky) — do NOT pick a city in another state!
                    filtered = []
            chosen = filtered[0] if filtered else None
            # Respect explicit country filter: if user requested CA and only GB London matched, reject!
            if chosen is not None and country_code and chosen[2] != country_code:
                chosen = None
            if chosen is not None:
                city_disp, reg_disp, cc, lat, lng, tz = chosen
                country_fr, continent, _default_tz = _COUNTRY_INFO[cc]
                return ResolvedGeo(
                    latitude=lat,
                    longitude=lng,
                    country=country_fr,
                    country_code=cc,
                    region=reg_disp,
                    city=city_disp,
                    continent=continent,
                    timezone=tz,
                    precision="city_center_verified",
                    source="avenqo_verified_gazetteer",
                )

    # US state centroid fallback (for smaller towns inside Superstore-utf8.csv)
    if (country_code in (None, "US")) and norm_region in _US_STATES:
        state_disp, lat, lng, tz = _US_STATES[norm_region]
        country_fr, continent, _ = _COUNTRY_INFO["US"]
        return ResolvedGeo(
            latitude=lat,
            longitude=lng,
            country=country_fr,
            country_code="US",
            region=state_disp,
            city=city.strip() if isinstance(city, str) and city.strip() else None,
            continent=continent,
            timezone=tz,
            precision="state_center_verified",
            source="avenqo_verified_gazetteer",
        )

    return None


def season_for_date_and_lat(dt: datetime | None, latitude: float | None) -> str:
    """Return astronomical season in French accounting for hemisphere."""
    if dt is None or latitude is None:
        return "Indéterminée"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    month_day = (dt.month, dt.day)
    if (3, 20) <= month_day < (6, 21):
        north_season = "Printemps"
    elif (6, 21) <= month_day < (9, 22):
        north_season = "Été"
    elif (9, 22) <= month_day < (12, 21):
        north_season = "Automne"

    else:
        north_season = "Hiver"

    if latitude >= 0:
        return north_season
    flip = {
        "Hiver": "Été",
        "Été": "Hiver",
        "Printemps": "Automne",
        "Automne": "Printemps",
    }
    return flip[north_season]


def infer_timezone_for_coords(latitude: float | None, longitude: float | None) -> str | None:
    if latitude is None or longitude is None:
        return None
    resolved = resolve_coordinates(latitude, longitude)
    return resolved.timezone if resolved else None

