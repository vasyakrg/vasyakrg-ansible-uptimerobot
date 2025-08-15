#!/usr/bin/python
# -*- coding: utf-8 -*-

DOCUMENTATION = r'''
---
module: uptimerobot
short_description: Manage UptimeRobot monitors
description:
  - Create, update, and delete monitors in UptimeRobot
  - Supports declarative configuration management
options:
  api_key:
    description: UptimeRobot API key
    required: true
    type: str
  monitors:
    description: List of monitors to manage
    required: true
    type: list
    elements: dict
    suboptions:
      name:
        description: Monitor name
        required: true
        type: str
      url:
        description: URL to monitor
        required: true
        type: str
      type:
        description: Monitor type
        type: str
        default: "http"
        choices: ["http", "https", "ping", "port", "keyword"]
      interval:
        description: Check interval in seconds
        type: int
        default: 300
      region:
        description: Monitoring region
        type: str
        default: "na"
        choices: ["na", "eu", "as", "oc"]
      httpMethodType:
        description: HTTP method for checks
        type: str
        default: "GET"
        choices: ["GET", "HEAD"]
      domainExpirationReminder:
        description: Enable domain expiration reminders
        type: bool
        default: true
      sslExpirationReminder:
        description: Enable SSL expiration reminders
        type: bool
        default: true
      checkSSLErrors:
        description: Check SSL errors
        type: bool
        default: true
      alert_contacts:
        description: Alert contact IDs (comma-separated string or null to disable)
        type: str
        default: null
  state:
    description: Desired state of monitors
    type: str
    default: present
    choices: ["present", "absent"]
author:
  - Your Name
'''

EXAMPLES = r'''
- name: Create monitors
  uptimerobot:
    api_key: "your_api_key"
    monitors:
      - name: "example.com"
        url: "https://example.com"
        interval: 300
        region: "eu"
'''

RETURN = r'''
operations:
  description: List of operations performed
  type: list
  returned: always
monitors:
  description: Current monitors state
  type: list
  returned: always
'''

import json
import time
import hashlib
from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.urls import fetch_url
from ansible.module_utils.six.moves.urllib.parse import urlencode


class RequestCache:
    """Simple cache for HTTP requests to avoid rate limiting"""

    def __init__(self, cache_time=60):
        self.cache_time = cache_time
        self.cache = {}

    def _get_cache_key(self, method, url, data=None):
        """Generate cache key for request"""
        key_data = f"{method}:{url}"
        if data:
            key_data += f":{json.dumps(data, sort_keys=True)}"
        return hashlib.md5(key_data.encode()).hexdigest()

    def get(self, method, url, data=None):
        """Get cached response if available and not expired"""
        cache_key = self._get_cache_key(method, url, data)

        if cache_key in self.cache:
            cached_time, cached_response = self.cache[cache_key]
            if time.time() - cached_time < self.cache_time:
                return cached_response

        return None

    def set(self, method, url, data, response):
        """Cache response with timestamp"""
        cache_key = self._get_cache_key(method, url, data)
        self.cache[cache_key] = (time.time(), response)


class UptimeRobotAPI:
    def __init__(self, module, api_key):
        self.module = module
        self.api_key = api_key
        self.base_url = "https://api.uptimerobot.com/v3"
        self.headers = {
            'Content-Type': 'application/json',
            'Cache-Control': 'no-cache'
        }
        self.cache = RequestCache(cache_time=60)

    def _auth_headers(self):
        headers = self.headers.copy()
        headers['Authorization'] = f'Bearer {self.api_key}'
        return headers

    def _monitor_payload_from_config(self, monitor_config, include_type=False):
        """Build API v3 payload from desired monitor config"""
        payload = {
            "friendlyName": monitor_config['name'],
            "url": monitor_config['url'],
            "interval": monitor_config.get('interval', 300),
            "httpMethodType": monitor_config.get('httpMethodType', 'GET'),
            "domainExpirationReminder": monitor_config.get('domainExpirationReminder', True),
            "sslExpirationReminder": monitor_config.get('sslExpirationReminder', True),
            "checkSSLErrors": monitor_config.get('checkSSLErrors', True)
        }

        # API v3 uses regionalData as a string
        region = monitor_config.get('region', 'na')
        payload["regionalData"] = region

        if include_type:
            payload["type"] = monitor_config.get('type', 'http')

        # Handle alert contacts - API v3 expects array of objects with alertContactId, threshold, recurrence
        alert_contacts = monitor_config.get('alert_contacts')
        if alert_contacts and alert_contacts != "null" and alert_contacts != "None":
            # Convert to list if it's a string
            if isinstance(alert_contacts, str):
                payload["assignedAlertContacts"] = [{"alertContactId": int(alert_contacts), "threshold": 0, "recurrence": 0}]
            elif isinstance(alert_contacts, list):
                payload["assignedAlertContacts"] = [{"alertContactId": int(ac), "threshold": 0, "recurrence": 0} for ac in alert_contacts]
            else:
                payload["assignedAlertContacts"] = [{"alertContactId": int(alert_contacts), "threshold": 0, "recurrence": 0}]

        return payload

    def _make_request(self, method, endpoint, data=None, headers=None):
        url = f"{self.base_url}{endpoint}"

        # Check cache for GET requests
        if method == 'GET':
            cached_response = self.cache.get(method, url, data)
            if cached_response:
                return cached_response

        if data:
            data_json = json.dumps(data)
        else:
            data_json = None

        # Use custom headers if provided, otherwise use default headers
        request_headers = headers if headers else self.headers

        response, info = fetch_url(
            self.module,
            url,
            data=data_json,
            headers=request_headers,
            method=method,
            timeout=30
        )

        if info['status'] == 429:
            retry_after = int(info.get('retry-after', 60))
            self.module.warn(f"Rate limit hit, waiting {retry_after} seconds")
            time.sleep(retry_after)
            return self._make_request(method, endpoint, data)

        if info['status'] not in [200, 201, 204]:
            self.module.fail_json(
                msg=f"API request failed: {info['status']} - {info.get('msg', 'Unknown error')}",
                response=info
            )

        if response:
            result = json.loads(response.read().decode('utf-8'))
            # Cache successful GET responses
            if method == 'GET':
                self.cache.set(method, url, data, result)
            return result
        return {}

    def get_monitors(self):
        """Get all monitors from UptimeRobot"""
        # API v3 uses GET /monitors with Bearer token
        response = self._make_request('GET', '/monitors', headers=self._auth_headers())
        return response.get('data', [])

    def create_monitor(self, monitor_config):
        """Create a new monitor"""
        headers = self._auth_headers()
        data = self._monitor_payload_from_config(monitor_config, include_type=True)

        response = self._make_request('POST', '/monitors', data, headers=headers)
        return response

    def update_monitor(self, monitor_id, monitor_config):
        """Update an existing monitor"""
        headers = self._auth_headers()
        data = self._monitor_payload_from_config(monitor_config, include_type=False)

        response = self._make_request('PATCH', f'/monitors/{monitor_id}', data, headers=headers)
        return response

    def delete_monitor(self, monitor_id):
        """Delete a monitor"""
        headers = self._auth_headers()

        response = self._make_request('DELETE', f'/monitors/{monitor_id}', headers=headers)
        return response

    def assign_alert_contacts(self, monitor_id, alert_contacts):
        """Assign alert contacts to a monitor"""
        headers = self._auth_headers()

        # Format alert contacts as required by API v3
        if isinstance(alert_contacts, str):
            alert_contacts_data = [{"alertContactId": int(alert_contacts), "threshold": 0, "recurrence": 0}]
        elif isinstance(alert_contacts, list):
            alert_contacts_data = [{"alertContactId": int(ac), "threshold": 0, "recurrence": 0} for ac in alert_contacts]
        else:
            alert_contacts_data = [{"alertContactId": int(alert_contacts), "threshold": 0, "recurrence": 0}]

        data = {"assignedAlertContacts": alert_contacts_data}

        # Try to assign alert contacts using PATCH
        response = self._make_request('PATCH', f'/monitors/{monitor_id}', data, headers=headers)
        return response


def get_monitor_name(api_monitor):
    """Extract monitor name from API response"""
    return api_monitor['friendlyName']


def run_module():
    module_args = dict(
        api_key=dict(type='str', required=True, no_log=True),
        monitors=dict(type='list', elements='dict', required=True),
        state=dict(type='str', default='present', choices=['present', 'absent'])
    )

    module = AnsibleModule(
        argument_spec=module_args,
        supports_check_mode=True
    )

    api_key = module.params['api_key']
    desired_monitors = module.params['monitors']
    state = module.params['state']

    api = UptimeRobotAPI(module, api_key)
    operations = []
    changed = False

    try:
        # Get current monitors
        current_monitors = api.get_monitors()

        # Debug: log what we got from API
        module.debug(f"API returned {len(current_monitors)} monitors")
        if current_monitors:
            module.debug(f"First monitor keys: {list(current_monitors[0].keys())}")
        else:
            module.warn("API returned empty monitor list - this might indicate an issue")

        # Lookup by name (v3: friendlyName)
        current_by_name = {}
        for m in current_monitors:
            try:
                fname = get_monitor_name(m)
                if fname:
                    current_by_name[fname] = m
            except KeyError as e:
                module.warn(f"Monitor missing friendlyName: {m}")
                continue

        desired_by_name = {m['name']: m for m in desired_monitors}

        # Debug: log our lookup results
        module.debug(f"Current monitors by name: {list(current_by_name.keys())}")
        module.debug(f"Desired monitors by name: {list(desired_by_name.keys())}")

        # If we have no current monitors but have desired ones, we need to create them
        # This handles the case where API returns empty list due to plan limits
        if not current_by_name and desired_by_name:
            module.warn("No existing monitors found in API response. This might be due to plan limits or API issues.")
            # For now, we'll proceed with creation attempts, but API will reject if at limit

        if state == 'present':
            desired_names = set(desired_by_name.keys())
            current_names = set(current_by_name.keys())

            to_create = sorted(desired_names - current_names)
            to_delete = sorted(current_names - desired_names)
            to_update = sorted(desired_names & current_names)

            # Create missing
            for name in to_create:
                monitor_cfg = desired_by_name[name]
                if not module.check_mode:
                    api.create_monitor(monitor_cfg)
                    operations.append(f"Created monitor: {name}")
                else:
                    operations.append(f"Would create monitor: {name}")
                changed = True

            # Update existing monitors
            for name in to_update:
                current_monitor = current_by_name[name]
                desired_monitor = desired_by_name[name]

                # Check if update is needed by comparing key fields
                needs_update = False

                # Get current region from API response
                current_region = current_monitor.get('regionalData', {}).get('REGION', ['na'])[0]
                desired_region = desired_monitor.get('region', 'na')

                                # Check alert contacts
                current_alert_contacts = current_monitor.get('assignedAlertContacts', [])
                desired_alert_contacts = desired_monitor.get('alert_contacts')

                # Convert desired to list of contact IDs for comparison
                if desired_alert_contacts and desired_alert_contacts != "null" and desired_alert_contacts != "None":
                    if isinstance(desired_alert_contacts, str):
                        desired_alert_contacts_list = [int(desired_alert_contacts)]
                    elif isinstance(desired_alert_contacts, list):
                        desired_alert_contacts_list = [int(ac) for ac in desired_alert_contacts]
                    else:
                        desired_alert_contacts_list = [int(desired_alert_contacts)]
                else:
                    desired_alert_contacts_list = []

                # Extract contact IDs from current alert contacts
                current_alert_contact_ids = [ac.get('alertContactId') for ac in current_alert_contacts if ac.get('alertContactId')]

                if (current_monitor.get('url') != desired_monitor['url'] or
                    current_monitor.get('interval') != desired_monitor.get('interval', 300) or
                    current_monitor.get('httpMethodType') != desired_monitor.get('httpMethodType', 'GET') or
                    current_region != desired_region or
                    current_monitor.get('checkSSLErrors') != desired_monitor.get('checkSSLErrors', True) or
                    current_monitor.get('sslExpirationReminder') != desired_monitor.get('sslExpirationReminder', True) or
                    current_monitor.get('domainExpirationReminder') != desired_monitor.get('domainExpirationReminder', True)):
                    needs_update = True

                # Check if alert contacts need update
                needs_alert_update = False
                if current_alert_contact_ids != desired_alert_contacts_list:
                    needs_alert_update = True

                if needs_update:
                    monitor_id = current_monitor.get('id')
                    if monitor_id:
                        if not module.check_mode:
                            api.update_monitor(monitor_id, desired_monitor)
                            operations.append(f"Updated monitor: {name}")
                        else:
                            operations.append(f"Would update monitor: {name}")
                        changed = True

                # Handle alert contacts separately
                if needs_alert_update and desired_alert_contacts and desired_alert_contacts != "null" and desired_alert_contacts != "None":
                    monitor_id = current_monitor.get('id')
                    if monitor_id:
                        if not module.check_mode:
                            try:
                                api.assign_alert_contacts(monitor_id, desired_alert_contacts)
                                operations.append(f"Updated alert contacts for: {name}")
                            except Exception as e:
                                module.warn(f"Failed to update alert contacts for {name}: {e}")
                        else:
                            operations.append(f"Would update alert contacts for: {name}")
                        changed = True

            # Delete extra
            for name in to_delete:
                monitor_id = current_by_name[name].get('id')
                if monitor_id:
                    if not module.check_mode:
                        api.delete_monitor(monitor_id)
                        operations.append(f"Deleted monitor: {name}")
                    else:
                        operations.append(f"Would delete monitor: {name}")
                    changed = True

        elif state == 'absent':
            # Delete all
            for name, m in current_by_name.items():
                monitor_id = m.get('id')
                if monitor_id:
                    if not module.check_mode:
                        api.delete_monitor(monitor_id)
                        operations.append(f"Deleted monitor: {name}")
                    else:
                        operations.append(f"Would delete monitor: {name}")
                    changed = True

        module.exit_json(
            changed=changed,
            operations=operations,
            monitors=current_monitors
        )

    except Exception as e:
        module.fail_json(msg=f"An error occurred: {str(e)}")


if __name__ == '__main__':
    run_module()
