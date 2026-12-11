"""Implementación real de `LeadRepository` sobre el ORM (1.D1).

Registrar en `settings.JARVIS_PORTS`:
    "lead_repository": "apps.leads.repository.DjangoLeadRepository"

Devuelve siempre dataclasses de `core.contracts.types` (copias), nunca modelos.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.utils import timezone

from core.contracts import types as ct
from core.contracts.ports import LeadNotFound, normalize_instagram_username

from . import aprender
from .models import Interaction, Lead

_BY_SCORE = (F("score").desc(nulls_last=True), "id")


def _contracts(qs: QuerySet[Lead]) -> list[ct.Lead]:
    return [lead.to_contract() for lead in qs]


def _cap(field: str, value: Any) -> str:
    """Texto que entra en la columna (`max_length` del modelo): lo que trae el scraping no tiene
    límite y Postgres rechaza la fila entera (se perdía un lead de una corrida ya paga)."""
    return str(value or "")[: Lead._meta.get_field(field).max_length]


class DjangoLeadRepository:
    """`LeadRepository` con Postgres (SQLite en tests)."""

    def _get(self, lead_id: int) -> Lead:
        try:
            return Lead.objects.get(pk=lead_id)
        except Lead.DoesNotExist:
            raise LeadNotFound(lead_id) from None

    def upsert_from_place(self, place: ct.PlaceData) -> ct.Lead:
        count = place.user_rating_count
        data = dict(
            nombre=_cap("nombre", place.nombre),
            direccion=_cap("direccion", place.direccion),
            telefono=_cap("telefono", place.telefono),
            web=_cap("web", place.web),
            rating=place.rating,
            user_rating_count=count if isinstance(count, int) and count >= 0 else None,
            types=list(place.types),
            refreshed_at=timezone.now(),
        )
        place_id = _cap("place_id", place.place_id)
        rubro, localidad = _cap("rubro", place.rubro), _cap("localidad", place.localidad)
        with transaction.atomic():
            lead = Lead.objects.select_for_update().filter(place_id=place_id).first()
            if lead is None:
                lead = Lead(
                    place_id=place_id,
                    rubro=rubro,
                    localidad=localidad,
                    source=ct.LeadSource.PLACES.value,
                    **data,
                )
                aprender.al_crear(lead)  # una regla "no buscar más" lo hace nacer descartado
            else:
                web_anterior = lead.web
                for key, value in data.items():
                    setattr(lead, key, value)
                lead.rubro = rubro or lead.rubro
                lead.localidad = localidad or lead.localidad
                # Sin web en Maps no se borra la que ya tenía (puede venir de su Instagram, leads-ig).
                lead.web = data["web"] or web_anterior
            lead.save()
            aprender.despues_de_crear(lead)
        return lead.to_contract()

    def create_manual(
        self,
        nombre: str,
        telefono: str = "",
        *,
        rubro: str = "",
        localidad: str = "",
        status: ct.LeadStatus = ct.LeadStatus.CONTACTAR,
        source: ct.LeadSource = ct.LeadSource.MANUAL,
    ) -> ct.Lead:
        lead = Lead.objects.create(
            nombre=nombre,
            telefono=telefono,
            rubro=rubro,
            localidad=localidad,
            status=ct.LeadStatus(status).value,
            source=ct.LeadSource(source).value,
        )
        return lead.to_contract()

    def get(self, lead_id: int) -> ct.Lead | None:
        lead = Lead.objects.filter(pk=lead_id).first()
        return lead.to_contract() if lead else None

    def pending_for_brief(self, n: int, now: datetime | None = None) -> list[ct.Lead]:
        now = ct.ensure_aware(now, "now") or timezone.now()
        qs = Lead.objects.filter(
            Q(status=ct.LeadStatus.SUGERIDO.value)
            | Q(status=ct.LeadStatus.MAS_TARDE.value, next_action_at__lte=now)
        ).order_by(*_BY_SCORE)
        return _contracts(qs[: max(n, 0)])

    def set_status(
        self, lead_id: int, status: ct.LeadStatus, next_action_at: datetime | None = None
    ) -> ct.Lead:
        lead = self._get(lead_id)
        lead.status = ct.LeadStatus(status).value
        lead.next_action_at = ct.ensure_aware(next_action_at, "next_action_at")
        lead.save(update_fields=["status", "next_action_at", "updated_at"])
        return lead.to_contract()

    def save_score(self, lead_id: int, score: ct.LeadScore) -> ct.Lead:
        lead = self._get(lead_id)
        lead.score_ia = score.score
        # Lo que Ulises le enseñó (apps/leads/aprender.py) ajusta el puntaje de la IA.
        lead.score, aplican = aprender.puntaje_final(lead)
        lead.motivo = score.motivo + (f" [Aprendido: {aprender.nota_ajuste(aplican)}]" if aplican else "")
        lead.servicio_sugerido = ct.ServiceKind(score.servicio_sugerido).value
        lead.save(update_fields=["score", "score_ia", "motivo", "servicio_sugerido", "updated_at"])
        return lead.to_contract()

    def list_by_status(self, status: ct.LeadStatus) -> list[ct.Lead]:
        qs = Lead.objects.filter(status=ct.LeadStatus(status).value).order_by(
            F("next_action_at").asc(nulls_last=True), *_BY_SCORE
        )
        return _contracts(qs)

    def search(self, text: str) -> list[ct.Lead]:
        needle = text.strip()
        if not needle:
            return []
        return _contracts(Lead.objects.filter(nombre__icontains=needle).order_by(*_BY_SCORE))

    def find_by_phone(self, phone: str) -> ct.Lead | None:
        target = ct.normalize_phone(phone)
        if not target:
            return None
        lead = Lead.objects.filter(telefono_normalizado=target).order_by("id").first()
        return lead.to_contract() if lead else None

    def stale(self, days: int, now: datetime | None = None) -> list[ct.Lead]:
        now = ct.ensure_aware(now, "now") or timezone.now()
        limit = now - timedelta(days=days)
        qs = (
            Lead.objects.filter(place_id__isnull=False)
            .filter(Q(refreshed_at__isnull=True) | Q(refreshed_at__lt=limit))
            .order_by("id")
        )
        return _contracts(qs)

    def add_interaction(
        self, lead_id: int, kind: ct.InteractionKind, text: str, **extra: Any
    ) -> ct.Interaction:
        lead = self._get(lead_id)
        interaction = Interaction.objects.create(
            lead=lead, kind=ct.InteractionKind(kind).value, text=text, extra=dict(extra)
        )
        return interaction.to_contract()

    def interactions(self, lead_id: int) -> list[ct.Interaction]:
        qs = Interaction.objects.filter(lead_id=lead_id).order_by("created_at", "id")
        return [i.to_contract() for i in qs]

    # --- Instagram y perfil de marca (5.D1) ---

    def set_instagram(self, lead_id: int, usuario: str) -> ct.Lead:
        """Guarda el usuario normalizado (`InvalidInstagramUsername` si no vale).

        Lo carga Ulises (`/ig <lead> @usuario`): queda `instagram_estado = confirmado` (leads-ig).
        Si cambia a una cuenta distinta, `brand_profile` e `instagram_perfil` se limpian: describían
        otra cuenta. Con el mismo usuario no se tocan.
        """
        normalizado = normalize_instagram_username(usuario)
        with transaction.atomic():
            try:
                lead = Lead.objects.select_for_update().get(pk=lead_id)
            except Lead.DoesNotExist:
                raise LeadNotFound(lead_id) from None
            fields = ["instagram", "instagram_estado", "updated_at"]
            if lead.instagram != normalizado:
                if lead.instagram:
                    lead.brand_profile = {}
                    fields.append("brand_profile")
                lead.instagram_perfil = {}
                fields.append("instagram_perfil")
                lead.instagram = normalizado
            if lead.instagram_estado != Lead.IGEstado.CONFIRMADO or "instagram_perfil" in fields:
                lead.instagram_estado = Lead.IGEstado.CONFIRMADO
                lead.save(update_fields=fields)
        return lead.to_contract()

    def save_brand_profile(self, lead_id: int, perfil: ct.BrandProfile) -> ct.Lead:
        lead = self._get(lead_id)
        lead.brand_profile = perfil.to_dict()
        lead.save(update_fields=["brand_profile", "updated_at"])
        return lead.to_contract()
