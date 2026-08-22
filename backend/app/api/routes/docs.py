import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DBSession
from app.models import Citation, DocChapter, DocSection
from app.schemas.docs import ChapterRead, CitationOut, SectionContent, SectionSummary

router = APIRouter(prefix="/repositories", tags=["docs"])


@router.get("/{repo_id}/chapters")
async def list_chapters(
    repo_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
) -> list[ChapterRead]:
    from app.models import Repository

    repo = await db.get(Repository, repo_id)
    if repo is None or repo.owner_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    chapters = (
        await db.scalars(
            select(DocChapter).where(DocChapter.repo_id == repo_id).order_by(DocChapter.ordering)
        )
    ).all()
    if not chapters:
        return []

    sections = (
        await db.scalars(
            select(DocSection).where(DocSection.repo_id == repo_id).order_by(DocSection.ordering)
        )
    ).all()

    by_chapter: dict[uuid.UUID, list[SectionSummary]] = {}
    for section in sections:
        by_chapter.setdefault(section.chapter_id, []).append(
            SectionSummary(
                slug=section.slug,
                title=section.title,
                state=section.state,
                low_confidence=section.low_confidence,
                ordering=section.ordering,
            )
        )

    return [
        ChapterRead(
            id=chapter.id,
            slug=chapter.slug,
            title=chapter.title,
            kind=chapter.kind,
            ordering=chapter.ordering,
            sections=by_chapter.get(chapter.id, []),
        )
        for chapter in chapters
    ]


@router.get("/{repo_id}/sections/{slug}")
async def get_section(
    repo_id: uuid.UUID,
    slug: str,
    current_user: CurrentUser,
    db: DBSession,
):
    from app.models import Repository

    repo = await db.get(Repository, repo_id)
    if repo is None or repo.owner_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    row = (
        await db.execute(
            select(DocSection, DocChapter)
            .join(DocChapter, DocSection.chapter_id == DocChapter.id)
            .where(DocSection.repo_id == repo_id, DocSection.slug == slug)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Section not found")
    section, chapter = row

    citations = (
        await db.scalars(
            select(Citation).where(Citation.section_id == section.id, Citation.verified.is_(True))
        )
    ).all()

    return SectionContent(
        slug=section.slug,
        chapter_slug=chapter.slug,
        chapter_title=chapter.title,
        title=section.title,
        content_md=section.content_md,
        state=section.state,
        low_confidence=section.low_confidence,
        generated_at_commit=section.generated_at_commit,
        generator=section.generator,
        citations=[
            CitationOut(
                file_path=c.file_path,
                start_line=c.start_line,
                end_line=c.end_line,
                commit_sha=c.commit_sha,
            )
            for c in citations
        ],
    )
