"""Prism-style Modrinth & CurseForge search and download client."""

from dataclasses import dataclass, field
import hashlib
import json
import os
import re
from typing import Callable, Optional
import requests


MODRINTH_API = "https://api.modrinth.com/v2"
CURSEFORGE_API = "https://api.curseforge.com/v1"
USER_AGENT = "MinecraftServerManagerPro/2.0 (github.com/minecraft-server-manager)"

CURSEFORGE_LOADER_IDS = {
    "forge": 1,
    "fabric": 4,
    "neoforge": 6,
}


@dataclass
class ModSearchResult:
    """Unified search result for Modrinth and CurseForge."""
    source: str  # "modrinth" | "curseforge"
    project_id: str
    title: str
    author: str
    description: str
    downloads: int
    icon_url: str
    project_type: str  # "mod" | "plugin"
    categories: list[str] = field(default_factory=list)
    page_url: str = ""
    slug: str = ""


@dataclass
class ModFileVersion:
    """Unified downloadable file/version metadata."""
    version_id: str
    name: str
    version_number: str
    filename: str
    download_url: Optional[str]
    file_size: int
    game_versions: list[str] = field(default_factory=list)
    loaders: list[str] = field(default_factory=list)
    release_type: str = "release"
    page_url: str = ""


class ModBrowserService:
    """Searches and downloads mods/plugins from Modrinth and CurseForge."""

    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    # ==================== MODRINTH ====================

    def search_modrinth(
        self,
        query: str = "",
        project_type: str = "mod",
        mc_version: Optional[str] = None,
        loader: Optional[str] = None,
        sort: str = "relevance",
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ModSearchResult], int]:
        """Search Modrinth v2 API."""
        facets = [[f"project_type:{project_type}"]]
        if mc_version:
            facets.append([f"versions:{mc_version}"])
        if loader:
            facets.append([f"categories:{loader}"])

        params = {
            "query": query,
            "facets": json.dumps(facets),
            "index": sort,
            "limit": limit,
            "offset": offset,
        }
        resp = self.session.get(f"{MODRINTH_API}/search", params=params, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()

        results = []
        for hit in data.get("hits", []):
            slug = hit.get("slug", hit.get("project_id", ""))
            results.append(
                ModSearchResult(
                    source="modrinth",
                    project_id=hit.get("project_id", ""),
                    title=hit.get("title", "Unknown"),
                    author=hit.get("author", "Unknown"),
                    description=hit.get("description", ""),
                    downloads=int(hit.get("downloads", 0)),
                    icon_url=hit.get("icon_url") or "",
                    project_type=hit.get("project_type", project_type),
                    categories=hit.get("display_categories") or hit.get("categories") or [],
                    page_url=f"https://modrinth.com/{project_type}/{slug}",
                    slug=slug,
                )
            )
        return results, int(data.get("total_hits", len(results)))

    def get_modrinth_versions(
        self,
        project_id: str,
        mc_version: Optional[str] = None,
        loader: Optional[str] = None,
    ) -> list[ModFileVersion]:
        """Fetch downloadable versions for a Modrinth project."""
        params = {}
        if mc_version:
            params["game_versions"] = json.dumps([mc_version])
        if loader:
            params["loaders"] = json.dumps([loader])

        resp = self.session.get(
            f"{MODRINTH_API}/project/{project_id}/version",
            params=params,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        items = resp.json()

        # Fallback without strict filters if nothing matched
        if not items and params:
            resp = self.session.get(
                f"{MODRINTH_API}/project/{project_id}/version",
                timeout=self.timeout,
            )
            resp.raise_for_status()
            items = resp.json()

        versions = []
        for ver in items:
            files = ver.get("files", [])
            if not files:
                continue
            primary = next((f for f in files if f.get("primary")), files[0])
            versions.append(
                ModFileVersion(
                    version_id=ver.get("id", ""),
                    name=ver.get("name", ver.get("version_number", "")),
                    version_number=ver.get("version_number", ""),
                    filename=primary.get("filename", "download.jar"),
                    download_url=primary.get("url"),
                    file_size=int(primary.get("size", 0)),
                    game_versions=ver.get("game_versions", []),
                    loaders=ver.get("loaders", []),
                    release_type=ver.get("version_type", "release"),
                )
            )
        return versions

    # ==================== CURSEFORGE ====================

    def search_curseforge(
        self,
        api_key: str,
        query: str = "",
        project_type: str = "mod",
        mc_version: Optional[str] = None,
        loader: Optional[str] = None,
        sort_field: int = 2,
        page_size: int = 20,
        index: int = 0,
    ) -> tuple[list[ModSearchResult], int]:
        """Search CurseForge v1 API (gameId=432 for Minecraft)."""
        if not api_key or not api_key.strip():
            raise ValueError("Для поиска по CurseForge требуется API-ключ (x-api-key).")

        # classId: 6 = Mods, 5 = Bukkit Plugins
        class_id = 5 if project_type == "plugin" else 6
        params = {
            "gameId": 432,
            "classId": class_id,
            "searchFilter": query,
            "sortField": sort_field,
            "sortOrder": "desc",
            "pageSize": page_size,
            "index": index,
        }
        if mc_version:
            params["gameVersion"] = mc_version
        if loader and loader.lower() in CURSEFORGE_LOADER_IDS and project_type == "mod":
            params["modLoaderType"] = CURSEFORGE_LOADER_IDS[loader.lower()]

        headers = {"x-api-key": api_key.strip(), "Accept": "application/json"}
        resp = self.session.get(
            f"{CURSEFORGE_API}/mods/search",
            params=params,
            headers=headers,
            timeout=self.timeout,
        )
        if resp.status_code == 403:
            raise PermissionError("Неверный или недействительный CurseForge API-ключ (403).")
        resp.raise_for_status()
        payload = resp.json()

        results = []
        for mod in payload.get("data", []):
            authors = [a.get("name", "") for a in mod.get("authors", []) if a.get("name")]
            logo = (mod.get("logo") or {}).get("thumbnailUrl") or (mod.get("logo") or {}).get("url") or ""
            cats = [c.get("name", "") for c in mod.get("categories", []) if c.get("name")]
            links = mod.get("links") or {}
            results.append(
                ModSearchResult(
                    source="curseforge",
                    project_id=str(mod.get("id", "")),
                    title=mod.get("name", "Unknown"),
                    author=", ".join(authors) or "Unknown",
                    description=mod.get("summary", ""),
                    downloads=int(mod.get("downloadCount", 0)),
                    icon_url=logo,
                    project_type=project_type,
                    categories=cats[:4],
                    page_url=links.get("websiteUrl", ""),
                    slug=mod.get("slug", ""),
                )
            )

        pagination = payload.get("pagination") or {}
        total = int(pagination.get("totalCount", len(results)))
        return results, total

    def get_curseforge_files(
        self,
        api_key: str,
        mod_id: str,
        mc_version: Optional[str] = None,
        loader: Optional[str] = None,
    ) -> list[ModFileVersion]:
        """Fetch downloadable files for a CurseForge project."""
        if not api_key or not api_key.strip():
            raise ValueError("Для загрузки с CurseForge требуется API-ключ.")

        params = {"pageSize": 30}
        if mc_version:
            params["gameVersion"] = mc_version
        if loader and loader.lower() in CURSEFORGE_LOADER_IDS:
            params["modLoaderType"] = CURSEFORGE_LOADER_IDS[loader.lower()]

        headers = {"x-api-key": api_key.strip(), "Accept": "application/json"}
        resp = self.session.get(
            f"{CURSEFORGE_API}/mods/{mod_id}/files",
            params=params,
            headers=headers,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        files = resp.json().get("data", [])

        # Fallback without filters if empty
        if not files and (mc_version or loader):
            resp = self.session.get(
                f"{CURSEFORGE_API}/mods/{mod_id}/files",
                params={"pageSize": 30},
                headers=headers,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            files = resp.json().get("data", [])

        rel_map = {1: "release", 2: "beta", 3: "alpha"}
        versions = []
        for f in files:
            versions.append(
                ModFileVersion(
                    version_id=str(f.get("id", "")),
                    name=f.get("displayName", f.get("fileName", "")),
                    version_number=f.get("fileName", ""),
                    filename=f.get("fileName", "mod.jar"),
                    download_url=f.get("downloadUrl"),
                    file_size=int(f.get("fileLength", 0)),
                    game_versions=f.get("gameVersions", []),
                    loaders=[],
                    release_type=rel_map.get(f.get("releaseType", 1), "release"),
                )
            )
        return versions

    # ==================== DOWNLOAD ====================

    def download_file(
        self,
        url: str,
        dest_dir: str,
        filename: str,
        progress_cb: Optional[Callable[[float], None]] = None,
    ) -> str:
        """Download a mod/plugin JAR into dest_dir atomically via a .part temp file."""
        os.makedirs(dest_dir, exist_ok=True)
        safe_name = os.path.basename(filename)
        dest_path = os.path.join(dest_dir, safe_name)
        tmp_path = dest_path + ".part"

        last_err = None
        for attempt in range(2):
            try:
                with requests.get(
                    url,
                    headers={"User-Agent": USER_AGENT},
                    stream=True,
                    timeout=(15, 60),
                ) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length", 0))
                    downloaded = 0

                    with open(tmp_path, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=16384):
                            if chunk:
                                f.write(chunk)
                                downloaded += len(chunk)
                                if progress_cb and total > 0:
                                    progress_cb(min(1.0, downloaded / total))

                if downloaded == 0 or (total > 0 and downloaded < total):
                    raise IOError(f"Неполная загрузка файла ({downloaded}/{total} байт)")

                os.replace(tmp_path, dest_path)
                if progress_cb:
                    progress_cb(1.0)
                return dest_path
            except Exception as ex:
                last_err = ex
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
        raise last_err

    # ==================== INSTALLED UPDATES & VERSION SWITCHING ====================

    @staticmethod
    def compute_sha1(filepath: str) -> str:
        h = hashlib.sha1()
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def lookup_modrinth_by_hashes(self, hashes: list[str]) -> dict[str, dict]:
        if not hashes:
            return {}
        resp = self.session.post(
            f"{MODRINTH_API}/version_files",
            json={"hashes": hashes, "algorithm": "sha1"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json() or {}

    def check_modrinth_updates(
        self,
        hashes: list[str],
        mc_version: Optional[str] = None,
        loader: Optional[str] = None,
    ) -> dict[str, ModFileVersion]:
        """Checks Modrinth for newer compatible versions of installed JARs by SHA-1."""
        if not hashes:
            return {}
        body: dict = {"hashes": hashes, "algorithm": "sha1"}
        if mc_version:
            body["game_versions"] = [mc_version]
        if loader:
            body["loaders"] = [loader]

        resp = self.session.post(
            f"{MODRINTH_API}/version_files/update",
            json=body,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json() or {}

        # Fallback without strict game_versions/loaders if nothing returned
        if not data and (mc_version or loader):
            resp = self.session.post(
                f"{MODRINTH_API}/version_files/update",
                json={"hashes": hashes, "algorithm": "sha1"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json() or {}

        updates: dict[str, ModFileVersion] = {}
        for h, ver in data.items():
            files = ver.get("files", [])
            if not files:
                continue
            primary = next((f for f in files if f.get("primary")), files[0])
            updates[h] = ModFileVersion(
                version_id=ver.get("id", ""),
                name=ver.get("name", ver.get("version_number", "")),
                version_number=ver.get("version_number", ""),
                filename=primary.get("filename", "download.jar"),
                download_url=primary.get("url"),
                file_size=int(primary.get("size", 0)),
                game_versions=ver.get("game_versions", []),
                loaders=ver.get("loaders", []),
                release_type=ver.get("version_type", "release"),
            )
        return updates

    def resolve_modrinth_project_for_jar(
        self, filepath: str, project_type: str = "plugin"
    ) -> tuple[Optional[str], Optional[str], str]:
        """Resolves (project_id, current_version_id, display_title) via SHA-1 or filename search."""
        sha1 = self.compute_sha1(filepath)
        try:
            found = self.lookup_modrinth_by_hashes([sha1])
            if sha1 in found:
                ver_obj = found[sha1]
                return ver_obj.get("project_id"), ver_obj.get("id"), os.path.basename(filepath)
        except Exception:
            pass

        # Fallback: clean filename -> search Modrinth
        stem = os.path.splitext(os.path.basename(filepath))[0]
        clean_name = re.split(r"[-_ ]+(?:\d|v\d|mc\d|bukkit|paper|spigot|forge|fabric|neoforge)", stem, maxsplit=1, flags=re.IGNORECASE)[0]
        clean_name = clean_name.replace("-", " ").replace("_", " ").strip() or stem
        results, _ = self.search_modrinth(query=clean_name, project_type=project_type, limit=5)
        if results:
            return results[0].project_id, None, results[0].title
        return None, None, os.path.basename(filepath)
