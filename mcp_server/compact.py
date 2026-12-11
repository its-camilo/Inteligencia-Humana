"""Recorta respuestas de la API para agentes (solo lectura, sin datos sensibles extra)."""
from __future__ import annotations

from typing import Any


def clamp_limit(limit: int | None, *, default: int, max_limit: int) -> int:
    if limit is None:
        return default
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, max_limit))


def paginate_list(items: list[Any], limit: int) -> dict[str, Any]:
    return {'count': len(items), 'limit': limit, 'results': items[:limit]}


def compact_post(row: dict[str, Any]) -> dict[str, Any]:
    subject = row.get('subject') or {}
    author = row.get('author') or {}
    return {
        'id': row.get('id'),
        'type': row.get('type'),
        'title': row.get('title'),
        'modality': row.get('modality'),
        'status': row.get('status'),
        'starts_at': row.get('starts_at'),
        'subject_name': subject.get('name') if isinstance(subject, dict) else None,
        'author_name': author.get('full_name') if isinstance(author, dict) else None,
        'response_count': row.get('response_count'),
        'price_cents': row.get('price_cents'),
    }


def compact_tutor(row: dict[str, Any]) -> dict[str, Any]:
    profile = row.get('tutor_profile') or {}
    subjects = profile.get('subjects') if isinstance(profile, dict) else None
    names = [s.get('name') for s in subjects if isinstance(s, dict)] if isinstance(subjects, list) else []
    return {
        'id': row.get('id'),
        'full_name': row.get('full_name'),
        'faculty': row.get('faculty'),
        'rating': row.get('rating'),
        'completed_tutorings': row.get('completed_tutorings'),
        'subjects': names[:8],
    }


def compact_session(row: dict[str, Any]) -> dict[str, Any]:
    post = row.get('post') or {}
    return {
        'id': row.get('id'),
        'status': row.get('status'),
        'starts_at': post.get('starts_at') if isinstance(post, dict) else None,
        'title': post.get('title') if isinstance(post, dict) else None,
        'modality': post.get('modality') if isinstance(post, dict) else None,
        'my_role': row.get('my_role'),
    }


def compact_notification(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'id': row.get('id'),
        'kind': row.get('kind'),
        'title': row.get('title'),
        'body': row.get('body'),
        'read': row.get('read'),
        'created_at': row.get('created_at'),
    }


def compact_subject(row: dict[str, Any]) -> dict[str, Any]:
    category = row.get('category') or {}
    return {
        'id': row.get('id'),
        'name': row.get('name'),
        'category': category.get('name') if isinstance(category, dict) else None,
    }


def filter_posts_by_date(posts: list[dict[str, Any]], fecha: str | None) -> list[dict[str, Any]]:
    if not fecha:
        return posts
    prefix = fecha.strip()
    if not prefix:
        return posts
    out: list[dict[str, Any]] = []
    for row in posts:
        starts = row.get('starts_at') or ''
        if isinstance(starts, str) and starts.startswith(prefix):
            out.append(row)
    return out