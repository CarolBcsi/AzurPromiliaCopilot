"""
Push notification on errors, the same OnePush config ALAS and SRC use:

    provider: bark
    key: xxxxxx

Set it in "Error.OnePushConfig", `provider: null` disables it.
"""
import yaml

from alasio.logger import logger


def handle_notify(_config, **kwargs):
    """
    Args:
        _config (str): Error.OnePushConfig, a yaml text
        **kwargs: title, content

    Returns:
        bool: If sent
    """
    try:
        config = {}
        for item in yaml.safe_load_all(_config):
            if isinstance(item, dict):
                config.update(item)
    except Exception:
        logger.error('Fail to load onepush config, skip sending')
        return False

    provider_name = config.pop('provider', None)
    if provider_name is None:
        logger.info('No provider specified, skip sending')
        return False

    try:
        import onepush.core
        from onepush import get_notifier
        from onepush.exceptions import OnePushException
        from onepush.providers.custom import Custom
    except ImportError:
        logger.error('onepush is not installed, skip sending')
        return False

    try:
        notifier = get_notifier(provider_name)
        required = notifier.params['required']
        config.update(kwargs)

        # pre check
        for key in required:
            if key not in config:
                logger.warning(f"Notifier {notifier.name} require param '{key}' but not provided")

        if isinstance(notifier, Custom):
            if 'method' not in config or config['method'] == 'post':
                config['datatype'] = 'json'
            if not isinstance(config.get('data'), dict):
                config['data'] = {}
            if 'title' in kwargs:
                config['data']['title'] = kwargs['title']
            if 'content' in kwargs:
                config['data']['content'] = kwargs['content']

        if provider_name.lower() == 'gocqhttp':
            access_token = config.get('access_token')
            if access_token:
                config['token'] = access_token

        resp = notifier.notify(**config)
        status = getattr(resp, 'status_code', 200)
        if status != 200:
            logger.warning(f'Push notify failed, HTTP code: {status}')
            return False
    except OnePushException:
        logger.error('Push notify failed')
        return False
    except Exception as e:
        logger.exception(e)
        return False

    logger.info('Push notify success')
    return True
