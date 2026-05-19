#!/usr/bin/env python3
"""Seed the database with initial plant data."""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import AsyncSessionLocal
from app.models.plant import Plant


# Sample plant data
PLANTS = [
    {
        "common_name": "Snake Plant",
        "scientific_name": "Sansevieria trifasciata",
        "care_level": "easy",
        "light_needs": "low",
        "water_needs": "low",
        "humidity": "low",
        "temp_range": {"min": 60, "max": 85},
        "toxicity": {"pets": True, "children": False, "details": "Mildly toxic to pets if ingested"},
        "size_category": "medium",
        "growth_rate": "slow",
        "image_url": "https://images.unsplash.com/photo-1593482892290-f54927ae1bb6",
        "description": "The Snake Plant is one of the most tolerant houseplants. It thrives in low light and requires minimal watering, making it perfect for beginners.",
        "care_instructions": "Water every 2-6 weeks, allowing soil to dry completely. Tolerates low light but grows faster in indirect light. Wipe leaves occasionally to remove dust.",
    },
    {
        "common_name": "Pothos",
        "scientific_name": "Epipremnum aureum",
        "care_level": "easy",
        "light_needs": "low",
        "water_needs": "moderate",
        "humidity": "moderate",
        "temp_range": {"min": 60, "max": 80},
        "toxicity": {"pets": True, "children": True, "details": "Toxic to cats, dogs, and humans if ingested"},
        "size_category": "medium",
        "growth_rate": "fast",
        "image_url": "https://images.unsplash.com/photo-1597055181300-e3633a917e98",
        "description": "Pothos is a trailing vine known for its heart-shaped leaves and air-purifying qualities. It's extremely forgiving and adapts to various conditions.",
        "care_instructions": "Water when top inch of soil is dry. Can tolerate low light but prefers bright, indirect light. Trim regularly to encourage bushier growth.",
    },
    {
        "common_name": "Monstera",
        "scientific_name": "Monstera deliciosa",
        "care_level": "moderate",
        "light_needs": "bright_indirect",
        "water_needs": "moderate",
        "humidity": "high",
        "temp_range": {"min": 65, "max": 85},
        "toxicity": {"pets": True, "children": True, "details": "Contains calcium oxalate crystals"},
        "size_category": "large",
        "growth_rate": "moderate",
        "image_url": "https://images.unsplash.com/photo-1614594975525-e45190c55d0b",
        "description": "The Swiss Cheese Plant is famous for its unique fenestrated leaves. It's a statement plant that adds a tropical feel to any space.",
        "care_instructions": "Water when top 2 inches of soil are dry. Needs bright, indirect light for best leaf development. Provide support for climbing. Mist regularly or use a humidifier.",
    },
    {
        "common_name": "Peace Lily",
        "scientific_name": "Spathiphyllum",
        "care_level": "easy",
        "light_needs": "low",
        "water_needs": "moderate",
        "humidity": "high",
        "temp_range": {"min": 65, "max": 80},
        "toxicity": {"pets": True, "children": True, "details": "Contains calcium oxalate, toxic if ingested"},
        "size_category": "medium",
        "growth_rate": "moderate",
        "image_url": "https://images.unsplash.com/photo-1593691509543-c55fb32d8de5",
        "description": "Peace Lilies are elegant plants with glossy leaves and beautiful white flowers. They're excellent air purifiers and tolerate low light well.",
        "care_instructions": "Keep soil consistently moist but not waterlogged. Will droop when thirsty - a helpful reminder! Blooms more in brighter light. Wipe leaves to keep them glossy.",
    },
    {
        "common_name": "ZZ Plant",
        "scientific_name": "Zamioculcas zamiifolia",
        "care_level": "easy",
        "light_needs": "low",
        "water_needs": "low",
        "humidity": "low",
        "temp_range": {"min": 60, "max": 75},
        "toxicity": {"pets": True, "children": True, "details": "All parts are toxic if ingested"},
        "size_category": "medium",
        "growth_rate": "slow",
        "image_url": "https://images.unsplash.com/photo-1632207691143-643e2a9a9361",
        "description": "The ZZ Plant has thick, waxy leaves that store water, making it incredibly drought-tolerant. Its glossy foliage adds a modern touch to any room.",
        "care_instructions": "Water every 2-3 weeks, allowing soil to dry completely. Thrives in low to bright indirect light. Very resilient - can tolerate neglect well.",
    },
    {
        "common_name": "Spider Plant",
        "scientific_name": "Chlorophytum comosum",
        "care_level": "easy",
        "light_needs": "medium",
        "water_needs": "moderate",
        "humidity": "moderate",
        "temp_range": {"min": 55, "max": 80},
        "toxicity": {"pets": False, "children": False, "details": "Non-toxic and safe for pets and children"},
        "size_category": "small",
        "growth_rate": "fast",
        "image_url": "https://images.unsplash.com/photo-1572688484438-313a6e50c333",
        "description": "Spider Plants are classic houseplants known for their arching leaves and baby plantlets. They're pet-safe and excellent air purifiers.",
        "care_instructions": "Water when top inch of soil is dry. Bright, indirect light is ideal but tolerates lower light. Produces 'babies' that can be propagated easily.",
    },
    {
        "common_name": "Rubber Plant",
        "scientific_name": "Ficus elastica",
        "care_level": "moderate",
        "light_needs": "bright_indirect",
        "water_needs": "moderate",
        "humidity": "moderate",
        "temp_range": {"min": 60, "max": 80},
        "toxicity": {"pets": True, "children": True, "details": "Sap can irritate skin and is toxic if ingested"},
        "size_category": "large",
        "growth_rate": "moderate",
        "image_url": "https://images.unsplash.com/photo-1459411552884-841db9b3cc2a",
        "description": "Rubber Plants feature large, glossy leaves in deep green or burgundy. They make excellent statement plants and can grow quite tall indoors.",
        "care_instructions": "Water when top few inches of soil are dry. Needs bright, indirect light for best color. Wipe leaves regularly to maintain their shine. Rotate for even growth.",
    },
    {
        "common_name": "Fiddle Leaf Fig",
        "scientific_name": "Ficus lyrata",
        "care_level": "expert",
        "light_needs": "bright_indirect",
        "water_needs": "moderate",
        "humidity": "high",
        "temp_range": {"min": 65, "max": 75},
        "toxicity": {"pets": True, "children": True, "details": "Toxic to pets and humans if ingested"},
        "size_category": "xlarge",
        "growth_rate": "moderate",
        "image_url": "https://images.unsplash.com/photo-1545241047-6083a3684587",
        "description": "The Fiddle Leaf Fig is a stunning plant with large, violin-shaped leaves. It's a designer favorite but requires consistent care.",
        "care_instructions": "Water when top 2 inches of soil are dry. Requires bright, indirect light - avoid direct sun. Hates being moved. Keep away from drafts and heating vents.",
    },
    {
        "common_name": "Boston Fern",
        "scientific_name": "Nephrolepis exaltata",
        "care_level": "moderate",
        "light_needs": "medium",
        "water_needs": "high",
        "humidity": "high",
        "temp_range": {"min": 60, "max": 75},
        "toxicity": {"pets": False, "children": False, "details": "Non-toxic and safe for pets"},
        "size_category": "medium",
        "growth_rate": "moderate",
        "image_url": "https://images.unsplash.com/photo-1459156212016-c812468e2115",
        "description": "Boston Ferns have graceful, arching fronds that add a lush, tropical feel. They're excellent for bathrooms due to their humidity needs.",
        "care_instructions": "Keep soil consistently moist. Loves humidity - mist daily or place on a pebble tray. Indirect light is best. Trim brown fronds to encourage new growth.",
    },
    {
        "common_name": "Calathea",
        "scientific_name": "Calathea orbifolia",
        "care_level": "expert",
        "light_needs": "medium",
        "water_needs": "moderate",
        "humidity": "high",
        "temp_range": {"min": 65, "max": 80},
        "toxicity": {"pets": False, "children": False, "details": "Non-toxic and pet-safe"},
        "size_category": "medium",
        "growth_rate": "slow",
        "image_url": "https://images.unsplash.com/photo-1637967886160-fd78dc3ce3f5",
        "description": "Calatheas are prized for their stunning patterned leaves. They're nicknamed 'prayer plants' because their leaves fold up at night.",
        "care_instructions": "Water with filtered water when top inch is dry. Needs high humidity and indirect light. Sensitive to tap water chemicals - use rainwater or filtered water.",
    },
    {
        "common_name": "Aloe Vera",
        "scientific_name": "Aloe barbadensis miller",
        "care_level": "easy",
        "light_needs": "bright_indirect",
        "water_needs": "low",
        "humidity": "low",
        "temp_range": {"min": 55, "max": 80},
        "toxicity": {"pets": True, "children": False, "details": "Toxic to cats and dogs if ingested"},
        "size_category": "small",
        "growth_rate": "moderate",
        "image_url": "https://images.unsplash.com/photo-1509423350716-97f9360b4e09",
        "description": "Aloe Vera is a succulent known for its medicinal gel. It's low-maintenance and produces offsets that can be propagated.",
        "care_instructions": "Water deeply but infrequently - every 2-3 weeks. Needs bright light, can tolerate some direct sun. Use well-draining cactus soil.",
    },
    {
        "common_name": "Philodendron",
        "scientific_name": "Philodendron hederaceum",
        "care_level": "easy",
        "light_needs": "medium",
        "water_needs": "moderate",
        "humidity": "moderate",
        "temp_range": {"min": 60, "max": 80},
        "toxicity": {"pets": True, "children": True, "details": "Contains calcium oxalate crystals"},
        "size_category": "medium",
        "growth_rate": "fast",
        "image_url": "https://images.unsplash.com/photo-1622547748225-3fc4abd2cca0",
        "description": "Heart-leaf Philodendron is a versatile trailing plant with glossy, heart-shaped leaves. It's perfect for hanging baskets or climbing a moss pole.",
        "care_instructions": "Water when top inch of soil is dry. Tolerates low light but grows faster in medium light. Easy to propagate from cuttings in water.",
    },
    {
        "common_name": "Chinese Evergreen",
        "scientific_name": "Aglaonema",
        "care_level": "easy",
        "light_needs": "low",
        "water_needs": "moderate",
        "humidity": "moderate",
        "temp_range": {"min": 60, "max": 80},
        "toxicity": {"pets": True, "children": True, "details": "Contains calcium oxalate"},
        "size_category": "medium",
        "growth_rate": "slow",
        "image_url": "https://images.unsplash.com/photo-1620127252536-03bdfab7c6ac",
        "description": "Chinese Evergreens come in many beautiful varieties with patterned leaves. They're incredibly tolerant of low light conditions.",
        "care_instructions": "Water when soil is partially dry. Tolerates low light well - variegated types need slightly more light. Avoid cold drafts.",
    },
    {
        "common_name": "Jade Plant",
        "scientific_name": "Crassula ovata",
        "care_level": "easy",
        "light_needs": "bright_indirect",
        "water_needs": "low",
        "humidity": "low",
        "temp_range": {"min": 55, "max": 75},
        "toxicity": {"pets": True, "children": False, "details": "Toxic to cats and dogs"},
        "size_category": "small",
        "growth_rate": "slow",
        "image_url": "https://images.unsplash.com/photo-1509423350716-97f9360b4e09",
        "description": "Jade Plants are beloved succulents with thick, oval leaves. They're considered lucky plants and can live for decades with proper care.",
        "care_instructions": "Water thoroughly when soil is completely dry. Needs bright light for compact growth. Use well-draining soil. Can be pruned to shape.",
    },
    {
        "common_name": "String of Pearls",
        "scientific_name": "Senecio rowleyanus",
        "care_level": "moderate",
        "light_needs": "bright_indirect",
        "water_needs": "low",
        "humidity": "low",
        "temp_range": {"min": 50, "max": 80},
        "toxicity": {"pets": True, "children": True, "details": "Toxic if ingested"},
        "size_category": "small",
        "growth_rate": "fast",
        "image_url": "https://images.unsplash.com/photo-1520302630591-fd1c66edc19d",
        "description": "String of Pearls is a unique trailing succulent with bead-like leaves. It makes a stunning hanging plant.",
        "care_instructions": "Water sparingly - when pearls start to look less plump. Bright, indirect light is essential. Very prone to overwatering - err on the side of dry.",
    },
]


async def seed_plants():
    """Seed the plants table with initial data."""
    print("Seeding plants database...")

    async with AsyncSessionLocal() as session:
        # Check if plants already exist
        from sqlalchemy import select, func
        count_result = await session.execute(select(func.count()).select_from(Plant))
        count = count_result.scalar()

        if count > 0:
            print(f"Database already has {count} plants. Skipping seed.")
            return

        # Add plants
        for plant_data in PLANTS:
            plant = Plant(**plant_data)
            session.add(plant)

        await session.commit()
        print(f"Successfully seeded {len(PLANTS)} plants!")


if __name__ == "__main__":
    asyncio.run(seed_plants())
