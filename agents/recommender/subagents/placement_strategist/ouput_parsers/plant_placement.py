import re
import xml.etree.ElementTree as ET
from typing import List, Any
from langchain_core.output_parsers import BaseOutputParser
from pydantic import BaseModel

from recommender.subagents.placement_strategist.ouput_parsers.models import PlantSpotRecommendation, PlantPlacement, ParserError


class PlantPlacementOutputParser(BaseOutputParser[PlantPlacement]):

    def parse(self, text: str) -> PlantPlacement | ParserError:
        if '```' in text:
            text = text.replace('```', '')

        try:
            xml_str = self._extract_xml(text)
        except ValueError as e:
            return ParserError(
                error_type="extraction_failed",
                raw_output=text,
                detail=str(e)
            )
        
        try:
            root = ET.fromstring(xml_str)
        except ET.ParseError as e:
            return ParserError(
                error_type="xml_parse_failed",
                raw_output=text,
                detail=f"Malformed XML: {e}"
            )
        
        try:
            return PlantPlacement(
                plant_spots=[self._parse_spot(spot) for spot in root.findall("Spot")]
            )
        except Exception as e:
            return ParserError(
                error_type="validation_failed",
                raw_output=text,
                detail=str(e)
            )

    def _extract_xml(self, text: str) -> str:
        # Strip ```xml ... ``` fences if present
        fenced = re.search(r"```xml\s*(.*?)```", text, re.DOTALL)
        if fenced:
            return fenced.group(1).strip()
        # Fallback: find raw <PlantPlacement>...</PlantPlacement>
        raw = re.search(r"(<PlantPlacement>.*?</PlantPlacement>)", text, re.DOTALL)
        if raw:
            return raw.group(1).strip()
        raise ValueError(
            "Could not extract XML from LLM output. "
            f"Expected ```xml ... ``` block or bare <PlantPlacement> tag. Got:\n{text[:300]}"
        )

    def _parse_spot(self, spot: ET.Element) -> PlantSpotRecommendation:
        return PlantSpotRecommendation(
            spot_id=self._get_text(spot, "id"),
            recommended_pot_size=self._get_text(spot, "RecommendedPot/Size"),
            recommended_pot_height=self._get_text(spot, "RecommendedPot/Height"),
            recommended_pot_design=self._get_text(spot, "Recommended/Design"),
            pot_size_recommendation_reason=self._get_text(spot, "RecommendedPot/SizeRecommendationReason"),
            recommended_plant_id=self._get_text(spot, "RecommendedPlant/id"),
            recommended_plant_scientific_name=self._get_text(spot, "RecommendedPlant/ScientificName"),
            plant_recommendation_reason=self._get_text(spot, "RecommendedPlant/RecommendationReason"),
        )

    # def _get_text(self, element: ET.Element, path: str) -> str:
    #     node = element.find(path)
    #     if node is None or node.text is None:
    #         return ""
    #     return node.text.strip()

    def _get_text(self, element: ET.Element, path: str) -> str:
        node = element.find(path)
        if node is None or node.text is None:
            return ""
        return self._clean_text(node.text)

    def _clean_text(self, text: str) -> str:
        # Replace unicode whitespace variants (\u202f, \u00a0, \u2009 etc.) with regular space
        text = re.sub(r'[\u00a0\u202f\u2009\u2003\u2002\u200b]', ' ', text)
        # Normalize newlines + indentation: collapse \n + surrounding whitespace into single \n
        text = re.sub(r'[ \t]*\n[ \t]*', '\n', text)
        # Collapse multiple consecutive newlines into one
        text = re.sub(r'\n{2,}', '\n', text)
        # Strip leading/trailing whitespace
        return text.strip()

    def get_format_instructions(self) -> str:
        return (
            "Return your response as XML wrapped in ```xml ... ``` fences, "
            "following this structure:\n"
            "```xml\n"
            "<PlantPlacement>\n"
            "    <Spot>\n"
            "        <id>spot_id_here</id>\n"
            "        <RecommendedPot>\n"
            "            <Size>7_cm</Size>\n"
            "            <SizeRecommendationReason>...</SizeRecommendationReason>\n"
            "        </RecommendedPot>\n"
            "        <RecommendedPlant>\n"
            "            <id>plant_id_here</id>\n"
            "            <ScientificName>...</ScientificName>\n"
            "            <RecommendationReason>...</RecommendationReason>\n"
            "        </RecommendedPlant>\n"
            "    </Spot>\n"
            "</PlantPlacement>\n"
            "```"
        )

    @property
    def _type(self) -> str:
        return "plant_placement_output_parser"