"""Update source and CDK of Mirror酱 for the update page, `/api/mod/apc/mirror/settings`. The CDK never comes out."""
import json
import re

import trio
from alasio.ext.starapi.param import HTTPExceptionJson
from alasio.ext.starapi.router import APIRouter
from alasio.logger import logger
from starlette.requests import Request
from starlette.responses import JSONResponse

from module.gui import mirror_source
from module.gui.mirror_source import MIRROR, PAGE, SOURCES, Settings

router = APIRouter('/mirror')
HEADERS = {'Cache-Control': 'no-store'}
_CDK = re.compile(r'[\x21-\x7e]{1,200}')


def view(lang):
    """
    Args:
        lang (str): Of the page

    Returns:
        dict: What the page shows. Without a RID it shows nothing
    """
    if not mirror_source.RID:
        return {'enabled': False}
    settings = MIRROR.settings
    return {
        'enabled': True,
        'source': settings.source,
        'has_cdk': bool(settings.cdk),
        'expires': MIRROR.expires if settings.cdk else 0,
        'busy': MIRROR.work is not None,
        'message': MIRROR.message(lang),
        'page': PAGE,
    }


@router.get('/settings')
async def mirror_view(request: Request):
    return JSONResponse(view(request.query_params.get('lang', '')), headers=HEADERS)


@router.post('/settings')
async def mirror_save(request: Request):
    """Body: source and / or cdk. An empty cdk deletes the saved one, without the key it stays"""
    if not mirror_source.RID:
        raise HTTPExceptionJson(404, err='NOT_FOUND')
    try:
        data = json.loads(await request.body())
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise HTTPExceptionJson(400, err='INVALID_DOCUMENT')
    source, cdk = data.get('source', MIRROR.settings.source), data.get('cdk', MIRROR.settings.cdk)
    cdk = cdk.strip() if isinstance(cdk, str) else None
    if source not in SOURCES:
        raise HTTPExceptionJson(400, err='INVALID_SOURCE')
    if cdk is None or (cdk and not _CDK.fullmatch(cdk)):
        raise HTTPExceptionJson(400, err='INVALID_CDK')
    try:
        await trio.to_thread.run_sync(MIRROR.save_settings, Settings(source, cdk))
    except OSError as e:
        logger.warning(f'[Mirror] The settings were not saved: {type(e).__name__}')
        raise HTTPExceptionJson(500, err='NOT_SAVED') from None
    logger.info(f'[Mirror] Update source: {source}, CDK: {"saved" if cdk else "none"}')
    return JSONResponse(view(request.query_params.get('lang', '')), headers=HEADERS)
