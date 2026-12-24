from __future__ import annotations

from core import config
from core.events import Event
import json
import logging
from datetime import datetime
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from pathlib import Path
from dataclasses import asdict
from core.metadata.detail_store import DetailStore
from core.model.game_notes import sync_notes_and_comment
from core.model.game_card import (
    GameCard,
    GameScope,
    SavedataConfig,
    VALID_STATUSES,
    normalize_str_list,
)

logger = logging.getLogger(__name__)

class GameManager:
    GAME_FILE = config.GAMES_DATA
    game_renamed = Event()
    game_deleted = Event()

    @staticmethod
    def add_game(exe, name, prefix, vndb):
        """ Adds a new game entry to the JSON data file. """
        logging.debug(f"add_game exe: {exe} name: {name} prefix: {prefix} vndb: {vndb}")

        games_dict = GameManager._load_data()

        new_card = GameCard(
            name=name,
            path=str(exe),
            prefix=prefix,
            vndb=vndb
        )
        
        games_dict[name] = new_card.to_dict()
        
        GameManager._save_data(games_dict)
        logging.info(f"Successfully added game '{name}'")

    @staticmethod
    def list_games(name_query=None):
        """
        Returns the games dictionary. 
        """
        raw_data = GameManager._load_data()
        
        # Convert raw dictionaries into GameCard objects
        games_collection = {
            name: GameCard.from_dict(name, data) 
            for name, data in raw_data.items()
        }

        if name_query:
            query = name_query.lower()
            return {
                name: card for name, card in games_collection.items() 
                if query in name.lower()
            }
            
        return games_collection

    @staticmethod
    def cleanup_detail_and_banner(detail_id: str, *, store: DetailStore | None = None) -> None:
        """删除 detail_id 对应文件及不再被引用的横幅缓存。"""
        if not detail_id:
            return
        detail_store = store or DetailStore()
        detail = detail_store.load(detail_id)
        banner_raw = str(detail.banner.local_path or "").strip()
        detail_store.delete(detail_id)
        GameManager.cleanup_banner(banner_raw, store=detail_store)

    @staticmethod
    def cleanup_banner(banner_raw: str, *, store: DetailStore | None = None) -> None:
        """删除横幅缓存；位于 DETAIL_ASSETS_DIR 之外或仍被任一游戏引用时保留。"""
        if not banner_raw:
            return
        detail_store = store or DetailStore()
        try:
            assets_root = config.DETAIL_ASSETS_DIR.resolve()
            banner_path = Path(banner_raw).resolve()
            banner_path.relative_to(assets_root)
        except (OSError, ValueError):
            return
        if not banner_path.is_file():
            return

        # 复制出来的游戏或横幅锁可能引用同一缓存文件
        games_dict = GameManager._load_data()
        for entry in games_dict.values():
            if not isinstance(entry, dict):
                continue
            locks = entry.get("meta_locks")
            locked_banner = str(locks.get("banner") or "").strip() if isinstance(locks, dict) else ""
            if locked_banner:
                try:
                    if Path(locked_banner).resolve() == banner_path:
                        return
                except OSError:
                    pass
            other_id = str(entry.get("detail_id") or "")
            if not other_id:
                continue
            other_banner = str(detail_store.load(other_id).banner.local_path or "").strip()
            if not other_banner:
                continue
            try:
                if Path(other_banner).resolve() == banner_path:
                    return
            except OSError:
                continue

        try:
            banner_path.unlink()
        except OSError as exc:
            logger.warning("删除横幅缓存失败 '%s': %s", banner_path, exc)

    @staticmethod
    def delete_game(name):
        """
        Deletes a game entry based on the name key.
        """
        games_dict = GameManager._load_data()

        try:
            if name in games_dict:
                raw_entry = games_dict[name]
                detail_id = str(raw_entry.get("detail_id") or "") if isinstance(raw_entry, dict) else ""
                del games_dict[name]
                GameManager._save_data(games_dict)
                if detail_id:
                    GameManager.cleanup_detail_and_banner(detail_id)
                logging.info(f"Game '{name}' has been removed from the library.")
                GameManager.game_deleted.emit(name)
                return True
            else:
                logging.error(f"Game '{name}' not found. Nothing to delete.")
                raise ValueError(f"Game '{name}' not found. Nothing to delete.")
        except Exception as e:
            logging.error(f"Failed to delete game: {e}")
            raise RuntimeError(f"Failed to delete game: {e}")

    @staticmethod
    def update_game(original_name: str, updates: dict):
        """
        Updates an existing game entry
        """
        raw_data = GameManager._load_data()
        
        if original_name not in raw_data:
            logging.error(f"Game '{original_name}' not found. Cannot update.")
            return

        current_card = GameCard.from_dict(original_name, raw_data[original_name])
        old_vndb = current_card.vndb
        old_savedata = asdict(current_card.savedata)

        for key, value in updates.items():
            attr_key = key.replace("-", "_")
            if key == "gamescope" and isinstance(value, dict):
                for gs_key, gs_val in value.items():
                    setattr(current_card.gamescope, gs_key, gs_val)
            elif key == "rtUpscaler" and isinstance(value, dict):
                for upscale_key, upscale_val in value.items():
                    setattr(current_card.rtUpscaler, upscale_key, upscale_val)
            elif key == "savedata" and isinstance(value, dict):
                current_card.savedata = SavedataConfig.from_dict(value)
                current_card.savedata_path = current_card.savedata.primary_path()
            elif key == "savedata_path" and "savedata" not in updates:
                current_card.savedata_path = str(value)
                current_card.savedata = SavedataConfig.from_dict(None, current_card.savedata_path)
            elif attr_key == "status":
                current_card.status = value if value in VALID_STATUSES else "not_started"
            elif attr_key in ("tags", "developers"):
                setattr(current_card, attr_key, normalize_str_list(value))
            elif hasattr(current_card, attr_key):
                setattr(current_card, attr_key, value)

        # 外部仅更新 comment 时同步回写公开短评；否则由 notes + public_note_id 推导 comment
        comment_only_update = "comment" in updates and "notes" not in updates and "public_note_id" not in updates
        current_card.notes, current_card.public_note_id, current_card.comment = sync_notes_and_comment(
            current_card.notes,
            current_card.public_note_id,
            current_card.comment,
            legacy_key=current_card.name,
            prefer_comment=comment_only_update,
        )
        
        new_name = current_card.name
        # Handle renaming: remove the old key if the name changed
        if new_name != original_name:
            del raw_data[original_name]

        # Reset GDrive sync manifest if savedata changed
        if asdict(current_card.savedata) != old_savedata:
            from core.savedata_manager import SavedataManager
            SavedataManager.reset_sync_manifest(new_name)

        # Save under the (potentially new) key
        current_card.update_date = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
        raw_data[new_name] = current_card.to_dict()
        GameManager._save_data(raw_data)
        if new_name != original_name:
            GameManager.game_renamed.emit(original_name, new_name)
        logging.info(f"Successfully updated '{new_name}'.")

    @staticmethod
    def _load_data():
        """ Internal helper to load JSON data safely """
        if not GameManager.GAME_FILE.exists():
            return {}
        try:
            with open(GameManager.GAME_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            return {}

    @staticmethod
    def _save_data(data):
        """ Internal helper to save JSON data safely """
        try:
            GameManager.GAME_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(GameManager.GAME_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        except Exception as e:
            logging.error(f"Failed to save to {GameManager.GAME_FILE}: {e}")
            raise RuntimeError(f"Failed to save json data: {e}")

    @staticmethod
    def get_game(name: str) -> Optional[GameCard]:
        """ Fetches a single game by name and returns it as a GameCard. """
        raw_data = GameManager._load_data()
        data = raw_data.get(name)
        
        if data:
            return GameCard.from_dict(name, data)
        return None

    @staticmethod
    def update_prefix_references(old_name: str, new_name: str):
        """Updates all games in the registry that use a specific prefix."""
        if not GameManager.GAME_FILE.exists():
            return

        logging.info(f"Updating game references: '{old_name}' -> '{new_name}'")
        
        games_data = GameManager._load_data()

        updated_count = 0
        for game_name, details in games_data.items():
            if details.get("prefix") == old_name:
                details["prefix"] = new_name
                details["update_date"] = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
                updated_count += 1
        
        if updated_count > 0:
            GameManager._save_data(games_data)
            logging.info(f"Updated {updated_count} game(s) to use new prefix name.")
        else:
            logging.info("No games were using this prefix.")

    @staticmethod
    def duplicate_game(name: str):
        """
        Creates a copy of an existing game with a unique name.
        """
        try:
            source_card = GameManager.get_game(name)
            if not source_card:
                logging.error(f"Cannot duplicate. Game '{name}' not found.")
                raise ValueError(f"Cannot duplicate. Game '{name}' not found.")

            games_dict = GameManager._load_data()
            
            # Generate a unique name
            base_name = f"{name} (Copy)"
            new_name = base_name
            counter = 1
            
            while new_name in games_dict:
                counter += 1
                new_name = f"{base_name} {counter}"

            # Create the copy
            new_data = source_card.to_dict()
            
            # Update the metadata for the copy
            new_data['name'] = new_name
            new_data['update_date'] = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
            new_data['last_played'] = "" # Reset play time for the copy
            if source_card.detail_id:
                new_data['detail_id'] = DetailStore().copy(source_card.detail_id)
            else:
                new_data['detail_id'] = ""

            games_dict[new_name] = new_data
            GameManager._save_data(games_dict)
            
            logging.info(f"Successfully duplicated '{name}' as '{new_name}'")
            return True
        except Exception as e:
            logging.error(f"Failed to duplicate game: {e}")
            raise RuntimeError(f"Failed to duplicate game: {e}")

    @staticmethod
    def export_game(name: str):
        """Create json with all game and prefix data"""
        
        source_card = GameManager.get_game(name)
        game_data = source_card.to_dict()

        # Remove personal fields from export
        game_data["path"] = ""
        game_data["last_played"] = ""
        game_data["status"] = "not_started"
        game_data["tags"] = []
        game_data["detail_id"] = ""
        game_data["my_rating"] = 0
        game_data["comment"] = ""
        game_data["private_comment"] = False
        game_data["notes"] = []
        game_data["public_note_id"] = ""
        game_data["meta_locks"] = {}
        game_data["meta_field_sources"] = {}
        game_data["meta_locked_sources"] = []
        game_data["cover_path"] = ""
        game_data["layout_path"] = ""
        game_data["pre_launch_script"] = ""
        game_data["pre_launch_script_wait"] = False
        game_data["exit_script"] = ""
        game_data["savedata_path"] = ""
        game_data["savedata"] = asdict(SavedataConfig())
        game_data["gdrive"] = False

        if str(game_data["gamescope"].get("enabled", "false")).lower() != "true":
            game_data["gamescope"]["parameters"] = ""

        prefix_json = PrefixManager.resolve_prefix_info(source_card.prefix)
        prefix_data = dict(prefix_json)
        prefix_data["path"] = ""
        raw_runner = prefix_data.get("runner", "")
        prefix_data["runner"] = Path(raw_runner).name

        export = {
            "game": game_data,
            "prefix": prefix_data or {}
        }
        
        return export

    @staticmethod
    def cleanup_env_vars(current_env_vars: list[str]):
        """
        Removes any environment variables from all games that are not in the env vars list.
        """
        games_data = GameManager._load_data()
        updated_any = False

        for game_name, details in games_data.items():
            env_dict = details.get("envvar", {})
            if not env_dict:
                continue

            keys_to_remove = [k for k in env_dict.keys() if k not in current_env_vars]

            if keys_to_remove:
                for k in keys_to_remove:
                    logging.info(f"Removing ghost variable '{k}' from game '{game_name}'")
                    del env_dict[k]
                
                details["update_date"] = datetime.today().strftime('%Y-%m-%d %H:%M:%S')
                updated_any = True

        if updated_any:
            GameManager._save_data(games_data)
            logging.info("Global environment variable cleanup complete.")