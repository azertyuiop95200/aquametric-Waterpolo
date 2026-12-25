from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class MatchStatCoding(Base):
    """Codage statistique d'un match (une ligne par match, CSV normalisé).

    Table nouvelle : créée par Base.metadata.create_all sans migration des tables existantes.
    """

    __tablename__ = "match_stat_codings"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    csv_text: Mapped[str] = mapped_column(Text, default="")
    team_a: Mapped[str] = mapped_column(String(80), default="")
    team_b: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(20), default="femmes")
    event_count: Mapped[int] = mapped_column(Integer, default=0)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchStatSheetForms(Base):
    """P2-1072 : formes (en-tête lu, équipe) des feuilles d'un quart qui composent le codage, pour qu'« Ajouter » un quart donne les mêmes
    situations qu'un import des quarts ensemble. JSON ``{'keys': {forme: situations écrites ?}, 'complete': bool}`` ; valable seulement pour la
    ``revision`` du codage où il a été écrit (tout autre changement du codage le rend caduc). Table nouvelle (create_all)."""

    __tablename__ = "match_stat_sheet_forms"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    forms_json: Mapped[str] = mapped_column(Text, default="")


class MatchBoxPeriodSheets(Base):
    """P1-1090 : feuilles par joueuse d'UNE période (« Q1.csv », « MT1.csv ») importées une par une, gardées telles quelles pour
    être additionnées quand toutes les périodes du match sont là (Q1 à Q4, ou MT1 et MT2). JSON ``{'kind': 'Q'|'MT', 'sheets':
    {période: [nom, texte]}}`` ; valable seulement tant que la feuille par joueuse enregistrée est celle écrite avec lui
    (``box_hash`` : tout autre import de feuille le rend caduc). Table nouvelle (create_all)."""

    __tablename__ = "match_box_period_sheets"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    box_hash: Mapped[str] = mapped_column(String(64), default="")
    sheets_json: Mapped[str] = mapped_column(Text, default="")


class MatchTeamPeriodSheets(Base):
    """P1-1091 : tableaux de totaux PAR ÉQUIPE d'un seul quart (« Q1.csv »…) importés un par un, gardés (JSON ``{période: [nom, tableau
    lu]}``) pour être additionnés quand Q1 à Q4 sont là ; valable tant que le tableau enregistré est celui écrit avec lui (``sheet_hash``).
    Table nouvelle (create_all)."""

    __tablename__ = "match_team_period_sheets"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    sheet_hash: Mapped[str] = mapped_column(String(64), default="")
    sheets_json: Mapped[str] = mapped_column(Text, default="")


class MatchDeclaredAcronyms(Base):
    """P2-1320 : sigles de club DÉCLARÉS à l'import (« LUC = notre équipe », P2-1319) pour un match saisi avec des noms courts, gardés
    pour les imports suivants du même match (« ajouter » un quart) : JSON ``{sigle minuscule: 'A'|'B'}``. Jamais deviné : seulement
    ce que l'utilisatrice a choisi ; un choix « non précisé » envoyé ensuite l'efface. Table nouvelle (create_all)."""

    __tablename__ = "match_declared_acronyms"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    acronyms_json: Mapped[str] = mapped_column(Text, default="")


class MatchBoxScore(Base):
    """Feuille de match en totaux par joueuse (importée), sans chronologie. Table nouvelle (create_all)."""

    __tablename__ = "match_box_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    csv_text: Mapped[str] = mapped_column(Text, default="")
    player_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchTeamSheet(Base):
    """P2-507 : tableau de totaux PAR ÉQUIPE importé (score, score par période, tirs, exclusions… par équipe), sans
    joueuses ni chronologie ; JSON de ``analytics.team_sheet.to_json``. Jamais converti en actions. Table nouvelle
    (create_all)."""

    __tablename__ = "match_team_sheets"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    sheet_json: Mapped[str] = mapped_column(Text, default="")
    source_name: Mapped[str] = mapped_column(String(200), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchYoutubeParts(Base):
    """Liens YouTube d'un match découpé en plusieurs vidéos (JSON ordonné, durées relevées par le lecteur).

    Table nouvelle (create_all). Rien n'est téléchargé : chaque partie est lue dans le lecteur YouTube.
    """

    __tablename__ = "match_youtube_parts"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    parts_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchStatSettings(Base):
    """Paramètres du codage d'un match : durée des périodes (jeunes 4 x 7 / 4 x 6) et des prolongations.

    Table nouvelle (create_all). Absente = règle seniors World Aquatics (4 x 8 min).
    """

    __tablename__ = "match_stat_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    period_s: Mapped[int] = mapped_column(Integer, default=480)
    overtime_s: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchPoolSettings(Base):
    """Longueur du terrain de jeu d'un match (P1-28), en mètres, 20 à 30.

    Table nouvelle (create_all), aucune colonne ajoutée à une table existante. Absente = défaut de la catégorie
    (``analytics.pool.Pool.for_category``). World Aquatics fixe 25 m pour les deux sexes depuis 2025 ; les bassins
    réels varient : zones, distances, suivi vidéo et cartes dépendent de cette longueur.
    """

    __tablename__ = "match_pool_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    length_m: Mapped[float] = mapped_column(Float, default=25.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchTacticsLink(Base):
    """Analyse Tracking 3D (``tracking3d_jobs.id``) rattachée à un match (P2-25) : son analyse tactique est résumée
    dans le rapport statistique et jointe à l'export. Table nouvelle (create_all) ; pas de clé étrangère vers
    ``tracking3d_jobs`` (module chargé à part) : le propriétaire de la tâche est revérifié à chaque lecture.
    """

    __tablename__ = "match_tactics_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    job_id: Mapped[int] = mapped_column(Integer, index=True)
    # P2-27 : instant vidéo du match = instant de la tâche (temps YouTube si connu) + offset_s ; None = non saisi.
    # Colonne ajoutée après coup : ``tracking_routes._ensure_tactics_offset_column`` l'ajoute aux bases existantes.
    offset_s: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    # P2-28 : à quelle équipe du match correspond la 1re équipe de l'analyse (``team_a_name``, « Blancs » par défaut) :
    # "A" = notre équipe (équipe A du codage), "B" = l'adversaire, None = non précisé (noms Tracking 3D conservés).
    team_a_is: Mapped[str | None] = mapped_column(String(10), nullable=True, default=None)
    # P2-32 : logiciel local, match importé en plusieurs fichiers (``local_matches.id``) : résultats du match ENTIER
    # (chaîne des fichiers, temps cumulé) au lieu de la seule tâche ``job_id`` (= 1er fichier). None = tâche seule.
    local_match_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchCapturePart(Base):
    """Capture d'onglet d'UNE partie d'un match en plusieurs liens YouTube (P2-18).

    Relie la session de capture aux analyses qu'elle a produites (dernières VisionAnalysis / AutonomousAnalysis
    du match à la fin de la session) avec le décalage de la partie dans la chronologie du match. Les analyses
    ne sont jamais supprimées : chaque partie garde la sienne. Table nouvelle (create_all).
    """

    __tablename__ = "match_capture_parts"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True)
    session_id: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    part: Mapped[int] = mapped_column(Integer, default=1)
    offset_s: Mapped[float] = mapped_column(Float, default=0)
    vision_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    autonomous_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchTracking(Base):
    """Suivi vidéo d'un match importé (P0-10) : calibration du bassin (repères cliqués) et état du suivi.

    Le résultat (positions en mètres par image, pistes anonymes, qualité) est un fichier JSON à part
    (``result_path``) ; la base ne garde que l'état. Table nouvelle (create_all).
    """

    __tablename__ = "match_trackings"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    calibration_json: Mapped[str] = mapped_column(Text, default="")
    calibration_error_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="calibrated")  # calibrated|queued|running|done|failed
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    result_path: Mapped[str] = mapped_column(String(500), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchCodingTimebase(Base):
    """P1-318 : instants vidéo du codage relevés sur le(s) lien(s) YouTube AVANT l'import d'un fichier vidéo.

    Clés des actions codées avec video_s au moment de l'import (JSON) et durée totale des liens si elle était relevée.
    Tant que ces actions restent dans le codage, leurs instants sont présentés « à vérifier » sur la vidéo importée
    (jamais recalés ni devinés). Table nouvelle (create_all).
    """

    __tablename__ = "match_coding_timebases"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    keys_json: Mapped[str] = mapped_column(Text, default="[]")
    link_duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MatchPendingPartInstants(Base):
    """P2-1400 : instants vidéo RELATIFS à une partie YouTube non calée (durées des liens précédents pas encore
    relevées), retirés du codage à l'import (P1-317). Gardés tels que le fichier les donnait (partie, instant dans la
    partie, action) pour être recalés quand la durée des parties précédentes est relevée — jamais devinés.
    Table nouvelle (create_all)."""

    __tablename__ = "match_pending_part_instants"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), unique=True, index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    items_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
