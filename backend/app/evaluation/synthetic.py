"""Synthetic benchmark documents with planted facts.

Everything here is fictional: the company, people, figures, course and dates.
The texts are fixed, so the generated PDFs are identical on every machine. Each
document plants specific retrieval and answering challenges:

Northwind annual report (6 pages)
  - a revenue table split across lines (numbers next to labels);
  - 2025 vs 2024 figures side by side (temporal confusion trap);
  - a list of campaigns that continues across a page break (pages 3-4);
  - facts that are NOT in the document (employee count) for abstention tests.

MKT-512 lecture slides (8 pages)
  - slide-style pages: a title and short bullets, like slides exported to PDF;
  - similar vocabulary on several slides (segmentation vs targeting vs positioning);
  - administrative facts (exam date, room, grading weights) on the last slide.

Generate with:  python -m app.evaluation.synthetic [output_dir]
"""

import sys
from pathlib import Path

from app.evaluation.simple_pdf import make_pdf, wrap_page

NORTHWIND_FILE = "northwind-annual-report-2025.pdf"
LECTURE_FILE = "mkt512-lecture4-consumer-behaviour.pdf"

NORTHWIND_PAGES: list[list[str]] = [
    [  # page 1
        "Northwind Coffee Roasters - Annual Report 2025",
        "",
        "Company overview",
        "",
        "Northwind Coffee Roasters was founded in 2014 in Lyon, France, by Amelie Roux and "
        "Tomasz Novak. The company roasts speciality coffee and operates its own cafes. At the "
        "end of 2025 Northwind operated 38 cafes in four countries: France, Belgium, Germany "
        "and Spain. The head office and the main roastery are located in Villeurbanne, near "
        "Lyon.",
        "",
        "Amelie Roux has been chief executive officer since the founding of the company. "
        "Tomasz Novak served as head of roasting until 2023, when he became chief operating "
        "officer. In 2025 the board appointed Ines Carvalho as chief marketing officer.",
        "",
        "Northwind's mission is to make traceable, carefully roasted coffee part of everyday "
        "life. The company buys green coffee from cooperatives in Ethiopia, Colombia, Peru and "
        "Rwanda.",
    ],
    [  # page 2
        "Financial highlights",
        "",
        "Revenue grew by 8.4 percent in 2025, from 64.4 million euros in 2024 to 69.8 million "
        "euros in 2025. Operating margin improved from 6.1 percent in 2024 to 7.3 percent in "
        "2025, mainly because of lower energy costs at the roastery.",
        "",
        "Revenue by country, 2025 (million euros):",
        "France: 41.2",
        "Belgium: 12.7",
        "Germany: 9.8",
        "Spain: 6.1",
        "Total: 69.8",
        "",
        "Revenue by country, 2024 (million euros):",
        "France: 39.0",
        "Belgium: 11.9",
        "Germany: 8.6",
        "Spain: 4.9",
        "Total: 64.4",
        "",
        "Online sales of coffee beans and subscriptions represented 11 percent of revenue in "
        "2025, compared with 9 percent in 2024. Spain was the fastest-growing country, with "
        "revenue up by roughly a quarter.",
    ],
    [  # page 3
        "Marketing and customers",
        "",
        "The Bean Club loyalty programme reached 214,000 active members at the end of 2025, "
        "up from 171,000 a year earlier. Members collect one stamp per drink and receive a "
        "free drink after nine stamps. About 46 percent of cafe transactions in 2025 were "
        "made by Bean Club members.",
        "",
        "Northwind's social media presence focuses on three channels: Instagram, TikTok and "
        "LinkedIn. Instagram remains the largest audience, while TikTok drove most of the "
        "growth in younger customers.",
        "",
        "In 2025 Northwind ran five marketing campaigns:",
        "- Morning Ritual: a television and video campaign about the first coffee of the day.",
        "- Roast Your Own: hands-on roasting workshops held in 12 cafes.",
        "- Cup Return: a deposit scheme for reusable cups, launched in Lyon and Brussels.",
    ],
    [  # page 4
        "- Origin Stories: short documentaries about partner farmers in Ethiopia and Peru.",
        "- Student Pass: a 20 percent discount for students during university exam periods.",
        "",
        "The Cup Return scheme avoided an estimated 310,000 single-use cups in its first "
        "year. Roast Your Own workshops sold out in nine of the twelve cafes that hosted them.",
        "",
        "Sustainability",
        "",
        "In 2025, 92 percent of green coffee was bought through direct trade relationships. "
        "All retail packaging has been compostable since March 2024. Northwind has committed "
        "to becoming carbon neutral across roasting and cafes by 2030, and to cutting "
        "roastery gas consumption by half by 2028 compared with 2022.",
        "",
        "Northwind pays partner cooperatives a premium of at least 0.60 euros per kilogram "
        "above the market price for green coffee.",
    ],
    [  # page 5
        "Main risks",
        "",
        "The board considers the following risks the most significant:",
        "- Green coffee price volatility, which affects roasting costs.",
        "- Climate events in producing countries, such as the frost in Brazil in 2021.",
        "- Rising rents for cafe locations in city centres.",
        "- Dependence on a single roastery site in Villeurbanne.",
        "- Difficulty recruiting and keeping trained baristas.",
        "",
        "To reduce the dependence on one site, Northwind is studying a second roastery near "
        "Barcelona. No decision has been taken yet.",
    ],
    [  # page 6
        "Outlook for 2026",
        "",
        "Northwind plans to open eight new cafes in 2026: six in Spain and two in Portugal, "
        "which would be its fifth country. The company also plans to launch a decaffeinated "
        "range processed with the Swiss Water method.",
        "",
        "Management expects revenue growth of 7 to 9 percent in 2026.",
        "",
        "The 2026 annual general meeting will be held on 18 June 2026 in Lyon.",
    ],
]

LECTURE_PAGES: list[list[str]] = [
    [  # slide 1
        "MKT-512 Consumer Behaviour",
        "Lecture 4: How consumers decide",
        "",
        "Lecturer: Dr. Helena Marsh",
        "Autumn term 2026",
    ],
    [  # slide 2
        "The consumer decision process",
        "",
        "- Five stages: need recognition, information search, evaluation of alternatives, "
        "purchase decision, post-purchase behaviour.",
        "- Consumers do not always go through every stage: routine purchases skip most of them.",
        "- High-involvement purchases (cars, housing, education) follow the full process.",
    ],
    [  # slide 3
        "The AIDA model",
        "",
        "- Attention: the message is noticed.",
        "- Interest: the consumer wants to know more.",
        "- Desire: the consumer wants the product.",
        "- Action: the consumer buys or signs up.",
        "- AIDA was proposed by E. St. Elmo Lewis in 1898.",
    ],
    [  # slide 4
        "Cognitive dissonance",
        "",
        "- Definition: the discomfort a consumer feels after a purchase when they doubt it "
        "was the right choice.",
        "- More likely after expensive, hard-to-reverse purchases.",
        "- Brands reduce it with reassurance: follow-up emails, warranties, easy returns.",
    ],
    [  # slide 5
        "Segmentation variables",
        "",
        "- Geographic: country, region, city size, climate.",
        "- Demographic: age, gender, income, education, family size.",
        "- Psychographic: lifestyle, values, personality.",
        "- Behavioural: usage rate, loyalty status, benefits sought, occasion.",
    ],
    [  # slide 6
        "Targeting and positioning",
        "",
        "- Targeting: choosing which segments to serve, based on size, growth, "
        "profitability and fit with the company's strengths.",
        "- Positioning: the place a brand wants to occupy in the consumer's mind relative "
        "to competitors.",
        "- A positioning statement names the target, the category, the key benefit and the "
        "reason to believe.",
    ],
    [  # slide 7
        "Case study: Northwind Coffee Roasters",
        "",
        "- Fictional case used in this course.",
        "- Discussion: how does the Bean Club loyalty programme reduce post-purchase "
        "cognitive dissonance?",
        "- Group task: write a positioning statement for Northwind's Student Pass.",
    ],
    [  # slide 8
        "Course information",
        "",
        "- Final exam: 14 January 2027, 9:00, room B204.",
        "- Assessment: group project 40 percent, midterm quiz 25 percent, final exam 35 percent.",
        "- Group project deadline: 5 December 2026.",
        "- Office hours: Tuesdays 14:00-16:00, room C110.",
    ],
]


def northwind_pdf() -> bytes:
    return make_pdf(
        [wrap_page(p) for p in NORTHWIND_PAGES],
        title="Northwind Coffee Roasters - Annual Report 2025",
    )


def lecture_pdf() -> bytes:
    return make_pdf(
        [wrap_page(p) for p in LECTURE_PAGES],
        title="MKT-512 Lecture 4: Consumer Behaviour",
    )


SYNTHETIC_DOCUMENTS = {NORTHWIND_FILE: northwind_pdf, LECTURE_FILE: lecture_pdf}


def write_all(directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, build in SYNTHETIC_DOCUMENTS.items():
        path = directory / name
        path.write_bytes(build())
        written.append(path)
    return written


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("../data/evaluation/documents")
    for path in write_all(target):
        print(f"wrote {path}")
