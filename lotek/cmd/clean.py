import shutil
from lotek.lib.util.logger import log


def cmd_clean(dirs, _config):
    """Clean the output directory and caches"""
    output = dirs.OUTPUT
    if output.exists():
        shutil.rmtree(output)
        log.info("Removed output/")
    for cache in (dirs.LOTEK_WARP, dirs.LOTEK_IMAGES):
        if cache.exists():
            shutil.rmtree(cache)
            log.info("Removed .lotek/%s/", cache.name)
    return 0
