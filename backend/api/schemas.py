from pydantic import BaseModel


class SearchResponse(BaseModel):
    id: int
    title: str | None
    artist: str | None
    date: str | None
    image_url: str
    thumbnail_url: str | None
    met_page_url: str | None
    credit_line: str | None
    object_name: str | None
    museum: str | None
    medium: str | None
    dimensions: str | None
    height: str | None
    width: str | None
    department: str | None
    classification: str | None
    culture: str | None
    period: str | None
    dynasty: str | None
    reign: str | None
    country: str | None
    accession_number: str | None
    is_public_domain: bool | None
    score: float
