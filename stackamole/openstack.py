from openstack import connection


class OpenStackCloud(object):
    """
    A wrapper for OpenStack cloud connections.

    Uses openstacksdk's Connection class to access orchestration (Heat)
    and compute (Nova) services.

    """
    os_options = (
        'os_auth_url',
        'os_auth_token',
        'os_username',
        'os_password',
        'os_user_id',
        'os_user_domain_id',
        'os_user_domain_name',
        'os_tenant_id',
        'os_tenant_name',
        'os_project_id',
        'os_project_name',
        'os_project_domain_id',
        'os_project_domain_name',
        'os_region_name'
    )

    def __init__(self, **options):
        # Store options for later use
        self._options = {}
        for os_option in self.os_options:
            self._options[os_option] = options.get(os_option)

    def get_connection(self):
        """
        Create and return an openstacksdk Connection object.

        """
        if self._options['os_auth_token']:
            # Token-based authentication
            auth_options = {
                'token': self._options['os_auth_token'],
                'auth_url': self._options['os_auth_url']
            }
        else:
            # Password-based authentication
            project_id = self._options['os_project_id'] or \
                self._options['os_tenant_id']
            project_name = self._options['os_project_name'] or \
                self._options['os_tenant_name']
            auth_options = {
                'username': self._options['os_username'],
                'user_id': self._options['os_user_id'],
                'user_domain_id': self._options['os_user_domain_id'],
                'user_domain_name': self._options['os_user_domain_name'],
                'password': self._options['os_password'],
                'auth_url': self._options['os_auth_url'],
                'project_id': project_id,
                'project_name': project_name,
                'project_domain_id':
                    self._options['os_project_domain_id'],
                'project_domain_name':
                    self._options['os_project_domain_name'],
            }

        return connection.Connection(
            auth=auth_options,
            region_name=self._options.get('os_region_name'),
        )
