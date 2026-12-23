/** Approximate centroids [lat, lon] used to place real regional sales on the dot map. Unknown labels are never plotted. */
type Entry = [string[], number, number];

const ENTRIES: Entry[] = [
  [["canada"], 56.1, -106.3],
  [["united states", "usa", "us", "etats-unis", "etats unis", "united states of america"], 39.8, -98.6],
  [["mexico", "mexique"], 23.6, -102.5],
  [["brazil", "bresil"], -10.8, -52.9],
  [["argentina", "argentine"], -34.6, -64.0],
  [["chile", "chili"], -33.4, -70.7],
  [["colombia", "colombie"], 4.6, -74.1],
  [["peru", "perou"], -9.2, -75.0],
  [["france"], 46.6, 2.4],
  [["united kingdom", "uk", "royaume-uni", "royaume uni", "great britain"], 54.0, -2.5],
  [["ireland", "irlande"], 53.4, -8.2],
  [["germany", "allemagne"], 51.2, 10.4],
  [["spain", "espagne"], 40.2, -3.7],
  [["portugal"], 39.6, -8.0],
  [["italy", "italie"], 42.8, 12.6],
  [["netherlands", "pays-bas", "pays bas"], 52.2, 5.3],
  [["belgium", "belgique"], 50.6, 4.7],
  [["switzerland", "suisse"], 46.8, 8.2],
  [["austria", "autriche"], 47.6, 14.1],
  [["sweden", "suede"], 62.0, 15.0],
  [["norway", "norvege"], 64.5, 11.5],
  [["denmark", "danemark"], 56.0, 10.0],
  [["finland", "finlande"], 64.0, 26.0],
  [["poland", "pologne"], 52.1, 19.4],
  [["greece", "grece"], 39.1, 22.9],
  [["turkey", "turquie"], 39.0, 35.2],
  [["russia", "russie"], 61.5, 99.0],
  [["ukraine"], 49.0, 31.4],
  [["morocco", "maroc"], 31.8, -7.1],
  [["algeria", "algerie"], 28.0, 2.6],
  [["tunisia", "tunisie"], 34.0, 9.5],
  [["egypt", "egypte"], 26.8, 30.0],
  [["nigeria"], 9.1, 8.7],
  [["south africa", "afrique du sud"], -29.0, 24.0],
  [["kenya"], 0.2, 37.9],
  [["senegal"], 14.5, -14.5],
  [["cote d'ivoire", "ivory coast"], 7.6, -5.5],
  [["saudi arabia", "arabie saoudite"], 24.0, 45.0],
  [["united arab emirates", "uae", "emirats arabes unis"], 24.3, 54.3],
  [["israel"], 31.4, 35.0],
  [["india", "inde"], 21.0, 78.0],
  [["pakistan"], 30.0, 69.4],
  [["china", "chine"], 35.0, 103.0],
  [["japan", "japon"], 36.2, 138.2],
  [["south korea", "coree du sud", "korea"], 36.5, 127.9],
  [["indonesia", "indonesie"], -2.5, 118.0],
  [["vietnam"], 16.0, 106.0],
  [["thailand", "thailande"], 15.0, 101.0],
  [["philippines"], 12.9, 122.7],
  [["singapore", "singapour"], 1.35, 103.8],
  [["malaysia", "malaisie"], 4.2, 102.0],
  [["australia", "australie"], -25.7, 134.5],
  [["new zealand", "nouvelle-zelande", "nouvelle zelande"], -41.0, 172.5],
  [["quebec", "québec"], 52.9, -73.5],
  [["ontario"], 50.0, -85.0],
  [["british columbia", "colombie-britannique", "colombie britannique"], 54.7, -125.6],
  [["alberta"], 55.0, -115.0],
  [["manitoba"], 54.8, -98.7],
  [["saskatchewan"], 54.4, -106.0],
  [["nova scotia", "nouvelle-ecosse", "nouvelle ecosse"], 45.0, -63.0],
  [["new brunswick", "nouveau-brunswick", "nouveau brunswick"], 46.5, -66.4],
  [["newfoundland and labrador", "terre-neuve-et-labrador"], 53.1, -57.7],
  [["prince edward island", "ile-du-prince-edouard"], 46.4, -63.3],
  [["california", "californie"], 36.8, -119.4],
  [["texas"], 31.0, -99.3],
  [["florida", "floride"], 27.8, -81.7],
  [["new york"], 42.9, -75.5],
  [["illinois"], 40.0, -89.2],
  [["washington"], 47.4, -120.7],
  [["massachusetts"], 42.3, -71.8],
  [["pennsylvania", "pennsylvanie"], 41.0, -77.8],
  [["ohio"], 40.3, -82.8],
  [["georgia", "georgie"], 32.7, -83.4],
  [["michigan"], 44.3, -85.4],
  [["north carolina", "caroline du nord"], 35.6, -79.4],
  [["virginia", "virginie"], 37.5, -78.7],
  [["arizona"], 34.3, -111.7],
  [["colorado"], 39.0, -105.5],
  [["nevada"], 39.3, -116.6],
  [["oregon"], 44.0, -120.5],
];

function normalize(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[’`]/g, "'")
    .trim();
}

const INDEX = new Map<string, [number, number]>();
for (const [names, lat, lon] of ENTRIES) for (const name of names) INDEX.set(normalize(name), [lat, lon]);

export function locateRegion(label: string): { lat: number; lon: number } | null {
  const hit = INDEX.get(normalize(label));
  return hit ? { lat: hit[0], lon: hit[1] } : null;
}
