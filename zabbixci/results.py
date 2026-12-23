from dataclasses import dataclass, field


@dataclass
class AssetResult:
    """
    Changes made to a single asset type in Zabbix. Templates are listed by UUID, other
    assets by name.
    """

    imported: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.imported or self.deleted)


@dataclass
class RunResult:
    """
    Outcome of a run. Evaluates to True when the run made changes, or would have made
    changes in a dry run.
    """

    dry_run: bool = False

    @property
    def changed(self) -> bool:
        raise NotImplementedError

    def stats(self) -> dict:
        """
        Counts of the run, suitable for serialization
        """
        raise NotImplementedError

    def __bool__(self) -> bool:
        return self.changed


@dataclass
class PushResult(RunResult):
    """
    Files changed in Git, as paths relative to the repository
    """

    added: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.added or self.modified or self.deleted)

    def stats(self) -> dict:
        return {
            "files": {
                "added": len(self.added),
                "modified": len(self.modified),
                "deleted": len(self.deleted),
            }
        }


@dataclass
class PullResult(RunResult):
    """
    Assets changed in Zabbix
    """

    templates: AssetResult = field(default_factory=AssetResult)
    images: AssetResult = field(default_factory=AssetResult)
    icon_maps: AssetResult = field(default_factory=AssetResult)
    scripts: AssetResult = field(default_factory=AssetResult)
    global_macros: AssetResult = field(default_factory=AssetResult)

    @property
    def assets(self) -> dict[str, AssetResult]:
        return {
            "templates": self.templates,
            "images": self.images,
            "icon_maps": self.icon_maps,
            "scripts": self.scripts,
            "global_macros": self.global_macros,
        }

    @property
    def changed(self) -> bool:
        return any(asset.changed for asset in self.assets.values())

    def stats(self) -> dict:
        return {
            name: {
                "imported": len(asset.imported),
                "deleted": len(asset.deleted),
                "failed": len(asset.failed),
            }
            for name, asset in self.assets.items()
        }


__all__ = ["AssetResult", "PullResult", "PushResult", "RunResult"]
