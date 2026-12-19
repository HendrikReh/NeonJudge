"""Prompt Library: named, versioned checkerplay prompt templates. Versions are immutable; editing saves a new one."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db.database import get_db
from ..db.models import PromptTemplate
from ..db.schemas import PromptTemplateCreate, PromptTextFields, PromptVersionCreate
from ..prompts.templates import DEFAULT_PROMPT, PromptText, validate_prompt_text

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


def serialize_prompt(t: PromptTemplate) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "version": t.version,
        "label": t.label,
        "notes": t.notes,
        "created_at": t.created_at.isoformat(),
        **prompt_text(t).to_dict(),
    }


def prompt_text(t: PromptTemplate) -> PromptText:
    return PromptText.from_dict({name: getattr(t, name) for name in PromptText.field_names()})


def _checked_text(body: PromptTextFields) -> PromptText:
    text = PromptText.from_dict(body.model_dump())
    errors = validate_prompt_text(text)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    return text


@router.get("")
def list_prompts(db: Session = Depends(get_db)):
    rows = db.query(PromptTemplate).order_by(PromptTemplate.name, PromptTemplate.version.desc()).all()
    return [serialize_prompt(t) for t in rows]


@router.get("/built-in")
def built_in_prompt():
    """The wording runs use when no saved prompt is chosen; a starting point for a new prompt."""
    return DEFAULT_PROMPT.to_dict()


@router.post("")
def create_prompt(body: PromptTemplateCreate, db: Session = Depends(get_db)):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name is empty")
    if db.query(PromptTemplate).filter(PromptTemplate.name == name).first():
        raise HTTPException(status_code=409, detail=f"A prompt named '{name}' exists: save a new version of it instead")
    t = PromptTemplate(name=name, version=1, notes=body.notes, **_checked_text(body).to_dict())
    db.add(t)
    db.commit()
    return serialize_prompt(t)


@router.post("/{prompt_id}/versions")
def create_version(prompt_id: int, body: PromptVersionCreate, db: Session = Depends(get_db)):
    base = db.get(PromptTemplate, prompt_id)
    if not base:
        raise HTTPException(status_code=404, detail="Prompt not found")
    latest = db.query(func.max(PromptTemplate.version)).filter(PromptTemplate.name == base.name).scalar() or 0
    t = PromptTemplate(name=base.name, version=latest + 1, notes=body.notes, **_checked_text(body).to_dict())
    db.add(t)
    db.commit()
    return serialize_prompt(t)


@router.delete("/{prompt_id}")
def delete_prompt(prompt_id: int, all_versions: bool = False, db: Session = Depends(get_db)):
    """Delete one version, or every version of its prompt. Runs keep their own copy of the prompt they used."""
    t = db.get(PromptTemplate, prompt_id)
    if not t:
        raise HTTPException(status_code=404, detail="Prompt not found")
    q = db.query(PromptTemplate).filter(PromptTemplate.name == t.name) if all_versions else None
    deleted = q.delete() if q is not None else (db.delete(t) or 1)
    db.commit()
    return {"deleted": deleted}
