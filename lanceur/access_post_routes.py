"""POST actions for remote access and device management in the local console."""

from wireguard_access import firewall


def _create_device(controller, data):
    platform = data.get('platform', 'android')
    if platform == 'android':
        return controller.wireguard.create_android(
            data.get('name'), controller.remote_backend()[1],
            data.get('owner', ''), data.get('kind', 'phone'),
        )
    if platform == 'windows':
        return controller.wireguard.create_desktop(
            data.get('name'), controller.remote_backend()[1], data.get('owner', ''),
        )
    raise ValueError('Plateforme attendue : Android ou Windows.')


def _retry_hermes(controller, data):
    if not controller.hermes:
        raise ValueError('Hermes n’est pas activé.')
    client = next((c for c in controller.remote.metadata()['clients'] if c['id'] == data.get('id')), None)
    if not client:
        raise ValueError('Accès inconnu.')
    if client.get('hermes_pending'):
        if client.get('creation_platform') == 'android':
            kind = client.get('device_kind')
            return controller.wireguard.create_android(
                client['name'], controller.remote_backend()[1], client.get('device_owner', ''),
                kind if kind in ('phone', 'tablet') else 'phone', resume=client['id'],
            )
        return controller.wireguard.create_desktop(
            client['name'], controller.remote_backend()[1], resume=client['id'],
        )
    controller.hermes.ensure(client['id'], client['name'])
    return {'message': 'Assistant Hermes prêt.'}


ACCESS_POST_ROUTES = {
    '/api/remote/policy': lambda controller, data: controller.wireguard.policy(data),
    '/api/devices/configure': lambda controller, data: controller.remote.device(data),
    '/api/devices/create': _create_device,
    '/api/devices/replace': lambda controller, data: controller.wireguard.replace(
        data.get('id'), controller.remote_backend()[1], data.get('platform', 'android'), data.get('name'), data.get('owner'), data.get('kind'),
    ),
    '/api/remote/configure': lambda controller, data: controller.wireguard.configure(data),
    '/api/remote/create-client': lambda controller, data: controller.wireguard.create_desktop(data.get('name'), controller.remote_backend()[1]),
    '/api/remote/access-code': lambda controller, data: {'code': controller.wireguard.desktop_access_code(data.get('id'))},
    '/api/remote/hermes-retry': _retry_hermes,
    '/api/remote/revoke': lambda controller, data: controller.wireguard.revoke(data.get('id')),
    '/api/remote/rename': lambda controller, data: controller.remote.rename(data.get('id'), data.get('name')),
    '/api/remote/delete': lambda controller, data: controller.wireguard.delete(data.get('id')),
    '/api/remote/firewall': lambda controller, data: firewall(controller.home),
    '/api/remote/activate': lambda controller, data: controller.wireguard.activate(controller.gateway is not None),
    '/api/remote/deactivate': lambda controller, data: controller.wireguard.deactivate(),
}
