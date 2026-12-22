from django.core.management.base import BaseCommand, CommandError

from pathlib import Path
import subprocess
import sys

from django.conf import settings


class Command(BaseCommand):
    help = (
        "Rebuild data/stations.json from the fuel-price CSV and the bundled "
        "offline US place index. Gazetteer source files are only required when "
        "regenerating data/us_places.json.gz."
    )

    def add_arguments(self, parser):
        parser.add_argument("--census", help="Path to Census place gazetteer TXT")
        parser.add_argument("--geonames", help="Path to GeoNames US.txt")

    def handle(self, *args, **options):
        script = Path(settings.BASE_DIR) / "scripts" / "build_offline_data.py"
        if not script.exists():
            raise CommandError(f"Missing build script: {script}")
        cmd = [sys.executable, str(script)]
        if options.get("census") and options.get("geonames"):
            cmd.extend([options["census"], options["geonames"]])
        elif options.get("census") or options.get("geonames"):
            raise CommandError("Pass both --census and --geonames, or neither.")
        completed = subprocess.run(cmd, check=False)
        if completed.returncode != 0:
            raise CommandError("Station index build failed.")
        self.stdout.write(self.style.SUCCESS("Station index rebuild finished."))
