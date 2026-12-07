# -*- coding: utf-8 -*-
from odoo import http
from odoo.http import request
import logging
import json
_logger = logging.getLogger(__name__)

RECORDS_PARAMS = {'model', 'limit', 'offset', 'search', 'search_field', 'group_by', 'order',
                  'action_domain', 'action_id', 'group_domain'}

class MobileAppController(http.Controller):

    @http.route('/mobile/login_with_session', type='json', auth='none', methods=['POST'], csrf=False, cors='*')
    def login_with_session(self, **kwargs):
        """
        Endpoint to validate a session ID from the mobile app.
        Checks if the provided X-Session-Id header corresponds to a valid, active session.
        Works across Odoo 14, 15, 16, 17, and 18.
        """
        # In newer Odoo versions (16+), headers are accessed slightly differently 
        # than older versions. We try the standard Werkzeug way first.
        try:
            # Try to get the session ID from the custom header first
            headers = request.httprequest.headers
            session_id = headers.get('X-Session-Id')
            
            if not session_id:
                return {'status': 'error', 'message': 'Missing X-Session-Id header'}

            # Get the session storage/store mechanism
            # In older Odoo (<=15): request.session.store
            # In newer Odoo (>=16): http.root.session_store
            session_store = getattr(http.root, 'session_store', None)
            if not session_store and hasattr(request, 'session'):
                session_store = getattr(request.session, 'store', None)
                
            if not session_store:
                # Fallback mechanism if we can't find the session store directly
                from odoo.tools._vendor.sessions import SessionStore
                # This is a bit hacky but works if the standard attributes changed
                return {'status': 'error', 'message': 'Could not access session store'}
            _logger.info("VALIDATING SESSION ID: %s", session_id)
            
            # Retrieve the session using the session ID
            # In werkzeug 0.x (Odoo <= 15): session_store.get(session_id)
            # In werkzeug 2.x+ (Odoo >= 16): session_store.get(session_id) still generally works
            _logger.info("SESSION STORE: %s", session_store)
            session = session_store.get(session_id)
            _logger.info("RETRIEVED SESSION: %s", session)
            
            # Odoo 17 session behavior workaround: sometimes the session is valid but uid is retrieved via a different key or property depending on how Werkzeug loaded it.
            if session and not session.get('uid') and hasattr(session, 'uid'):
                session['uid'] = session.uid

            if not session:
               return {'status': 'error', 'message': 'Invalid or expired session'}

            # Check if the session is authenticated (has a UID)
            uid = session.get('uid')
            
            if not uid:
                 return {'status': 'error', 'message': 'Session is not authenticated (no uid)'}

            # Verify the user exists and is active
            # We need to use the environment with sudo to check the user as we aren't fully auth'd
            # In newer Odoo, we might need request.env(su=True) instead of sudo()
            try:
                env = request.env(user=1) # Use superuser environment
            except TypeError:
                 env = request.env['res.users'].sudo().env # Fallback for older odoo

            user = env['res.users'].browse(uid)
            if not user.exists() or not user.active:
                return {'status': 'error', 'message': 'User associated with session is inactive or deleted'}

            # Return success with basic user info
            return {
                'status': 'success',
                'user': {
                    'id': user.id,
                    'name': user.name,
                    'login': user.login
                }
            }

        except Exception as e:
            _logger.exception("Error during mobile session validation")
            return {'status': 'error', 'message': str(e)}

    @http.route('/mobile/db_list', type='json', auth='none', methods=['POST'], csrf=False, cors='*')
    def db_list(self, **kwargs):
        """
        Return the list of databases available on this Odoo server.
        Works even when no database is selected (auth='none').
        If list_db is disabled in the server config, returns an empty list.
        """
        # import wdb;wdb.set_trace()
        try:
            from odoo.service.db import list_dbs
            databases = list_dbs(force=True)
            return {'success': True, 'databases': databases}
        except Exception as e:
            _logger.warning("Could not list databases: %s", e)
            return {'success': True, 'databases': []}

    @http.route('/mobile_login', type='json', auth='public', methods=['POST'], csrf=False, cors='*')
    def mobile_login(self, **kwargs):
        """
        Endpoint to authenticate a user from the mobile app.
        Checks if the provided email and password correspond to a valid user.
        Accepts an optional 'db' parameter to select the target database.
        """
        try:
            data = request.params
            email = data.get('email')
            password = data.get('password')

            if not email or not password:
                return {'success': False, 'error': 'Missing email or password'}

            # Use the provided db name, or fall back to the current database
            db = data.get('db') or request.env.cr.dbname
            uid = request.session.authenticate(db, email, password)

            if uid:
                session_id = request.session.sid
                return {
                    'success': True,
                    'uid': uid,
                    'session_id': session_id
                }
            else:
                return {'success': False, 'error': 'Invalid credentials'}

        except Exception as e:
            _logger.exception("Error during mobile login")
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/installed_apps', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def get_installed_apps(self, **kwargs):
        """
        Endpoint to return the apps visible to the current user in the Odoo web menu.
        This mirrors the Odoo web client by returning root-level menus the user has access to.
        """
        try:
            user = request.env.user

            # Odoo web shows root menus (parent_id = False) that the user can access.
            # ir.ui.menu respects access rights automatically via its _visible_menu_ids method.
            visible_menu_ids = request.env['ir.ui.menu']._visible_menu_ids()
            root_menus = request.env['ir.ui.menu'].browse(visible_menu_ids).filtered(
                lambda m: not m.parent_id
            ).sorted(key=lambda m: m.sequence)

            apps_list = []
            for menu in root_menus:
                # web_icon format is typically "module,static/description/icon.png"
                icon = ''
                if menu.web_icon:
                    parts = menu.web_icon.split(',')
                    if len(parts) == 2:
                        icon = '/%s/%s' % (parts[0].strip(), parts[1].strip())

                apps_list.append({
                    'name': menu.name or '',
                    'display_name': menu.name or '',
                    'summary': '',
                    'category': '',
                    'icon': icon,
                    'menu_id': menu.id,
                })

            return {
                'success': True,
                'user_name': user.name,
                'apps': apps_list,
            }

        except Exception as e:
            _logger.exception("Error fetching installed apps")
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/app_menus', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def get_app_menus(self, **kwargs):
        """
        Given a root menu_id, return the visible sub-menu tree.
        Each leaf menu includes its action's model so the mobile app can fetch records.
        For kanban dashboard menus, extract action links from the kanban template.
        """
        try:
            data = request.params
            root_menu_id = data.get('menu_id')
            if not root_menu_id:
                return {'success': False, 'error': 'Missing menu_id'}

            visible_menu_ids = request.env['ir.ui.menu']._visible_menu_ids()
            all_menus = request.env['ir.ui.menu'].browse(visible_menu_ids)

            def _extract_kanban_actions(action):
                """
                If the action is a kanban view, parse its XML template and extract
                <a type="action" name="%(xml_id)d"> links as virtual child menus.
                """
                try:
                    if not hasattr(action, 'view_mode') or 'kanban' not in (action.view_mode or ''):
                        return []
                    
                    model_name = action.res_model
                    if not model_name:
                        return []
                    
                    # Get the kanban view arch
                    Model = request.env[model_name]
                    view = Model.get_view(view_type='kanban')
                    arch = view.get('arch', '')
                    if not arch:
                        return []
                    
                    import lxml.etree as etree
                    import re
                    doc = etree.fromstring(arch.encode('utf-8') if isinstance(arch, str) else arch)
                    
                    # Find all <a type="action" name="%(xml_id)d"> elements
                    results = []
                    virtual_id = -1
                    for a_tag in doc.iter('a'):
                        if a_tag.get('type') == 'action':
                            raw_name = a_tag.get('name', '')
                            # Extract text label
                            label = (a_tag.text or '').strip()
                            if not label:
                                # Try to get text from all children
                                label = ''.join(a_tag.itertext()).strip()
                            
                            # Also check for a heading above this <a> in sibling nodes
                            heading = ''
                            parent = a_tag.getparent()
                            if parent is not None:
                                for child in parent:
                                    if child.tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                                        heading = ''.join(child.itertext()).strip()
                                    if child is a_tag:
                                        break
                            
                            display_name = heading if heading else label
                            if not display_name:
                                continue
                            
                            # Resolve %(xml_id)d to actual action record
                            match = re.match(r'%\((.+?)\)d', raw_name)
                            if not match:
                                continue
                            
                            xml_id = match.group(1)
                            try:
                                action_rec = request.env.ref(xml_id)
                            except Exception:
                                continue
                            
                            if not action_rec:
                                continue
                            
                            res_model = ''
                            if hasattr(action_rec, 'res_model'):
                                res_model = action_rec.res_model or ''
                            
                            results.append({
                                'id': virtual_id,
                                'name': display_name,
                                'model': res_model,
                                'action_id': action_rec.id,
                                'action_type': action_rec._name,
                                'children': [],
                                'has_children': False,
                            })
                            virtual_id -= 1
                    
                    return results
                except Exception as e:
                    _logger.warning("Failed to extract kanban actions: %s", e)
                    return []

            def _get_children(parent_id):
                children = all_menus.filtered(
                    lambda m: m.parent_id.id == parent_id
                ).sorted(key=lambda m: m.sequence)
                result = []
                for menu in children:
                    # Resolve action to get model name
                    model = ''
                    action_id = None
                    action_type = ''
                    if menu.action:
                        action = menu.action
                        action_type = action._name  # e.g. 'ir.actions.act_window'
                        if hasattr(action, 'res_model'):
                            model = action.res_model or ''
                        action_id = action.id

                    sub_children = _get_children(menu.id)
                    
                    # If this is a leaf menu pointing to a kanban dashboard,
                    # extract action links as virtual children
                    if not sub_children and menu.action and action_type == 'ir.actions.act_window':
                        kanban_actions = _extract_kanban_actions(menu.action)
                        if kanban_actions:
                            sub_children = kanban_actions
                    
                    result.append({
                        'id': menu.id,
                        'name': menu.name or '',
                        'model': model,
                        'action_id': action_id,
                        'action_type': action_type,
                        'children': sub_children,
                        'has_children': len(sub_children) > 0,
                    })
                return result

            menu_tree = _get_children(root_menu_id)

            return {
                'success': True,
                'menus': menu_tree,
            }

        except Exception as e:
            _logger.exception("Error fetching app menus")
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/records', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def get_records(self, **kwargs):
        """
        Fetch records for a given model with pagination.
        Returns records, total count, and field metadata (labels + types).
        """
        try:
            data = request.params
            model_name = data.get('model')
            if not model_name:
                return {'success': False, 'error': 'Missing model'}
            # A misspelt parameter (e.g. 'domain' for 'action_domain') would silently widen the
            # search; name it in the answer so callers can tell.
            ignored_params = sorted(set(data) - RECORDS_PARAMS)
            if ignored_params:
                _logger.warning("/mobile/records ignored parameter(s): %s", ", ".join(ignored_params))

            limit = data.get('limit', 20)
            offset = data.get('offset', 0)
            search_query = data.get('search', '')
            search_field = data.get('search_field', '')
            group_by = data.get('group_by', '')
            order = data.get('order', 'id desc')

            if group_by:
                order = f"{group_by} asc, {order}"

            Model = request.env[model_name]

            # Build domain — start with action_domain if provided (from stat buttons / actions)
            action_domain = data.get('action_domain', [])
            domain = list(action_domain) if action_domain else []
            
            # If action_id is provided from menus, try to extract its explicit domain
            action_id = data.get('action_id')
            if action_id:
                try:
                    action_rec = request.env['ir.actions.act_window'].sudo().browse(action_id)
                    if action_rec.exists() and action_rec.domain:

                        from odoo.tools.safe_eval import safe_eval
                        from odoo.tools import safe_eval as safe_eval_tools

                        safe_datetime = safe_eval_tools.datetime
                        safe_time = safe_eval_tools.time

                        from dateutil.relativedelta import relativedelta
                        
                        eval_context = {
                            'uid': request.env.uid,
                            'datetime': safe_datetime,
                            'time': safe_time,
                            'context_today': lambda: safe_datetime.datetime.now(),
                            'relativedelta': relativedelta,
                            'current_date': safe_datetime.date.today().strftime('%Y-%m-%d'),
                            'context': request.env.context,
                        }
                        
                        action_dom_eval = safe_eval(action_rec.domain, eval_context)
                        if isinstance(action_dom_eval, list):
                            domain.extend(action_dom_eval)
                            _logger.info("Applied Action Domain from action %s: %s", action_id, action_dom_eval)
                except Exception as e:
                    _logger.warning("Could not evaluate action domain for action_id %s: %s", action_id, e)
            
            if search_query:
                if search_field and search_field in Model._fields:
                    field_type = Model._fields[search_field].type
                    if field_type in ('integer', 'float', 'monetary'):
                        try:
                            domain.append((search_field, '=', float(search_query)))
                        except ValueError:
                            domain.append(('id', '=', -1))
                    elif field_type == 'many2one':
                        domain.append((search_field + '.name', 'ilike', search_query))
                    else:
                        domain.append((search_field, 'ilike', search_query))
                else:
                    # Try to search on 'name' or 'display_name' if they exist
                    name_field = 'name' if 'name' in Model._fields else 'display_name'
                    domain.append((name_field, 'ilike', search_query))
            _logger.info("MOBILE RECORDS — model=%s, action_id=%s, action_domain=%s, final_domain=%s",
                         model_name, action_id, action_domain, domain)

            # Per-group counts (computed on the full domain, before the group filter)
            groups_meta = []
            if group_by and group_by in Model._fields:
                try:
                    for g in Model.read_group(domain, [group_by], [group_by], lazy=False, orderby=group_by):
                        val = g.get(group_by)
                        if isinstance(val, (list, tuple)) and len(val) == 2:
                            val = val[1]
                        title = str(val) if val not in (None, False, '') else 'None'
                        groups_meta.append({
                            'title': title,
                            'count': g.get('__count', g.get(group_by + '_count', 0)),
                            'domain': g.get('__domain', []),
                        })
                except Exception as e:
                    _logger.warning("read_group failed for %s.%s: %s", model_name, group_by, e)

            # Restrict to one group when a tab is selected (server-side filter)
            group_domain = data.get('group_domain')
            if group_domain and isinstance(group_domain, list):
                domain = domain + group_domain

            # Get total count
            total_count = Model.search_count(domain)

            # Determine which fields to read — pick key visible fields
            all_fields = Model.fields_get()
            # Filter to show meaningful fields (skip internal/technical ones)
            skip_types = {'binary', 'one2many', 'many2many', 'html', 'reference'}
            skip_names = {
                'id', 'create_uid', 'write_uid', 'create_date', 'write_date',
                '__last_update', 'activity_ids', 'message_ids', 'message_follower_ids',
                'message_partner_ids', 'message_channel_ids', 'website_message_ids',
                'access_url', 'access_token', 'access_warning',
            }

            display_fields = []
            for fname, finfo in all_fields.items():
                if fname in skip_names:
                    continue
                if finfo.get('type') in skip_types:
                    continue
                if not finfo.get('string'):
                    continue
                display_fields.append(fname)

            # Limit to first 8 most important fields to keep it clean
            # Prioritize: name, state/status fields, date fields, then others
            priority_fields = []
            other_fields = []
            
            # Custom priority fields per model
            model_priorities = {
                'lerm.srf.sample': ['discipline_id', 'group_id', 'material_id', 'state'],
                'lerm.eln': ['discipline', 'group', 'material', 'state'],
                'lerm.civil.srf': ['customer', 'srf_date', 'state'],
            }
            custom_priority = model_priorities.get(model_name, [])

            for f in display_fields:
                if custom_priority:
                    if f in custom_priority:
                        priority_fields.append(f)
                    else:
                        other_fields.append(f)
                else:
                    if f in ('name', 'display_name', 'state', 'stage_id', 'partner_id',
                             'date', 'date_order', 'date_start'):
                        priority_fields.append(f)
                    else:
                        other_fields.append(f)

            if custom_priority:
                priority_fields.sort(key=lambda x: custom_priority.index(x) if x in custom_priority else 999)

            selected_fields = (priority_fields + other_fields)[:8]

            # Always include 'name' or 'display_name' if available
            if 'name' in all_fields and 'name' not in selected_fields:
                selected_fields.insert(0, 'name')
            elif 'display_name' not in selected_fields:
                selected_fields.insert(0, 'display_name')

            # Always include grouped field in selected_fields to fetch it properly
            if group_by and group_by not in selected_fields:
                selected_fields.append(group_by)

            # Fetch records
            records = Model.search_read(
                domain,
                fields=selected_fields,
                limit=limit,
                offset=offset,
                order=order or False,
            )

            # Process many2one fields to return [id, name] → just the name string
            for rec in records:
                for key, val in rec.items():
                    if isinstance(val, (list, tuple)) and len(val) == 2 and isinstance(val[0], int):
                        rec[key] = val[1]  # Use display name

            # Build field metadata
            fields_meta = {}
            for fname in selected_fields:
                if fname in all_fields:
                    finfo = all_fields[fname]
                    fields_meta[fname] = {
                        'label': finfo.get('string', fname),
                        'type': finfo.get('type', 'char'),
                    }

            # Build search field metadata (All non-technical fields)
            search_fields_meta = {}
            for fname, finfo in all_fields.items():
                if fname in skip_names or finfo.get('type') in skip_types:
                    continue
                if not finfo.get('string'):
                    continue
                search_fields_meta[fname] = {
                    'label': finfo.get('string', fname),
                    'type': finfo.get('type', 'char'),
                }

            return {
                'success': True,
                'records': records,
                'total_count': total_count,
                'fields': fields_meta,
                'search_fields': search_fields_meta,
                'groups': groups_meta,
                'limit': limit,
                'offset': offset,
                'ignored_params': ignored_params,
            }

        except Exception as e:
            _logger.exception("Error fetching records for model: %s", data.get('model', ''))
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/download_report', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def download_report(self, **kwargs):
        """
        Call a button method on a record (e.g. print_nabl_report),
        get the ir.actions.report it returns, render the PDF,
        and return it as base64 for mobile download.
        """
        import base64
        data = request.params or kwargs
        try:
            model_name = data.get('model')
            record_id = data.get('id')
            method_name = data.get('method')

            _logger.info("DOWNLOAD REPORT payload: model=%s, id=%s, method=%s", model_name, record_id, method_name)

            if not model_name or not record_id or not method_name:
                return {'success': False, 'error': f'Missing model ({model_name}), id ({record_id}), or method ({method_name})'}

            Model = request.env[model_name]
            record = Model.browse(int(record_id))

            if not record.exists():
                return {'success': False, 'error': 'Record not found'}

            # Call the button method (e.g. print_nabl_report)
            method = getattr(record, method_name, None)
            if not method or not callable(method):
                return {'success': False, 'error': f'Method {method_name} not found on {model_name}'}

            action = method()
            _logger.info("Report action returned: %s", action)

            if not action or action.get('type') != 'ir.actions.report':
                return {'success': False, 'error': 'Method did not return a report action'}

            report_name = action.get('report_name')
            report_data = action.get('data', {})

            if not report_name:
                return {'success': False, 'error': 'No report_name in action'}

            # Find the report action record
            report_action = request.env['ir.actions.report']._get_report_from_name(report_name)
            if not report_action:
                return {'success': False, 'error': f'Report {report_name} not found'}

            # Render the PDF
            # Pass the data context (fromsample, inreport, nabl, etc.)
            # Crucially, emulate the frontend environment by putting active_id in data['context']
            report_data['context'] = {
                'active_id': record.id,
                'active_ids': [record.id],
                'active_model': model_name
            }

            pdf_content, content_type = report_action.with_context(
                **report_data.get('context', {})
            )._render_qweb_pdf(report_action.id, [record.id], data=report_data)

            if not pdf_content:
                return {'success': False, 'error': 'Failed to render PDF'}

            # Generate filename
            filename = f"{record.display_name or model_name}_{method_name}.pdf"
            filename = filename.replace(' ', '_').replace('/', '_')

            return {
                'success': True,
                'pdf_base64': base64.b64encode(pdf_content).decode('utf-8'),
                'filename': filename,
                'content_type': 'application/pdf',
            }

        except Exception as e:
            _logger.exception("Error in download_report: model=%s, id=%s, method=%s",
                            data.get('model', ''), data.get('id', ''), data.get('method', ''))
            return {'success': False, 'error': str(e)}


    @http.route('/mobile/name_search', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def name_search(self, **kwargs):
        """ Search for records by name in a given model. Used for Many2one field lookups. """
        data = request.params or kwargs
        try:
            model = data.get('model')
            query = data.get('query', '')
            limit = data.get('limit', 30)
            domain = data.get('domain', [])

            if not model:
                return {'success': False, 'error': 'Model is required'}

            Model = request.env[model]
            results = Model.name_search(name=query, args=domain, limit=limit)
            # results is a list of (id, display_name) tuples
            return {
                'success': True,
                'records': [{'id': r[0], 'name': r[1]} for r in results],
            }

        except Exception as e:
            _logger.exception("Error in name_search for model: %s", data.get('model', ''))
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/record_read', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def read_record(self, **kwargs):
        """ Read a single record by ID with all its fields. """
        data = request.params or kwargs
        try:
            model = data.get('model')
            record_id = data.get('id')
            
            if not model or not record_id:
                return {'success': False, 'error': 'Model and ID are required'}
                
            Model = request.env[model]
            record = Model.browse(record_id)
            
            if not record.exists():
                return {'success': False, 'error': 'Record not found'}
                
            # Read all fields
            record_data = record.read()[0]
            
            # Resolve names for x2many fields to display richer data
            for fname, val in record_data.items():
                if isinstance(val, list) and val and isinstance(val[0], int):
                    # Check if it's an x2many field by looking at the model fields
                    field_def = Model._fields.get(fname)
                    if not field_def:
                        continue
                    field_type = field_def.type
                    if field_type in ['one2many', 'many2many']:
                        rel_model = field_def.comodel_name
                        if rel_model:
                            try:
                                rel_records = request.env[rel_model].sudo().browse(val)
                                RelModel = request.env[rel_model].sudo()
                                rel_fields = RelModel.fields_get()
                                
                                # Find the primary many2one field (first m2o that isn't the parent link)
                                primary_m2o = None
                                parent_field = None
                                for rf_name, rf_info in rel_fields.items():
                                    if rf_info.get('type') == 'many2one':
                                        # Skip the parent link field (points back to current model)
                                        if rf_info.get('relation') == model:
                                            parent_field = rf_name
                                            continue
                                        if not primary_m2o:
                                            primary_m2o = rf_name
                                
                                # Build enriched data: {id, display_name, primary_m2o_field: [id, name], ...}
                                enriched = []
                                if primary_m2o:
                                    m2o_relation = rel_fields[primary_m2o].get('relation', '')
                                    for r in rel_records:
                                        item = {
                                            'id': r.id,
                                            'display_name': r.display_name,
                                            '_primary_m2o_field': primary_m2o,
                                            '_primary_m2o_model': m2o_relation,
                                        }
                                        # Read the primary m2o value
                                        m2o_val = getattr(r, primary_m2o, False)
                                        if m2o_val:
                                            item[primary_m2o] = [m2o_val.id, m2o_val.display_name]
                                        else:
                                            item[primary_m2o] = False
                                        enriched.append(item)
                                    record_data[fname] = enriched
                                else:
                                    # Fallback: just [id, display_name]
                                    record_data[fname] = [[r.id, r.display_name] for r in rel_records]
                            except Exception as e:
                                _logger.warning("Could not enrich x2many field %s: %s", fname, e)
            
            return {
                'success': True,
                'data': record_data,
            }

        except Exception as e:
            _logger.exception("Error reading record %s in model %s", data.get('id', ''), data.get('model', ''))
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/record_create', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def create_record(self, **kwargs):
        """ Create a new record in the specified model. """
        data = request.params or kwargs
        try:
            model = data.get('model')
            values = data.get('values', {})
            context = data.get('context', {})
            
            if not model or not values:
                return {'success': False, 'error': 'Model and values are required'}
                
            Model = request.env[model]
            if context:
                Model = Model.with_context(**context)
            
            # Clean up the values (e.g. remove many2one tuples if they slip through, though frontend should handle this)
            clean_values = self._clean_form_values(values, Model)
                
            record = Model.create(clean_values)
            
            return {
                'success': True,
                'id': record.id,
                'message': 'Record created successfully',
            }

        except Exception as e:
            _logger.exception("Error creating record in model %s", data.get('model', ''))
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/record_update', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def update_record(self, **kwargs):
        """ Update an existing record in the specified model. """
        data = request.params or kwargs
        try:
            model = data.get('model')
            record_id = data.get('id')
            values = data.get('values', {})
            
            if not model or not record_id or not values:
                return {'success': False, 'error': 'Model, ID, and values are required'}
                
            Model = request.env[model]
            record = Model.browse(record_id)
            
            if not record.exists():
                return {'success': False, 'error': 'Record not found'}
                
            clean_values = self._clean_form_values(values, Model)
                
            record.write(clean_values)
            
            return {
                'success': True,
                'id': record.id,
                'message': 'Record updated successfully',
            }

        except Exception as e:
            _logger.exception("Error updating record %s in model %s", data.get('id', ''), data.get('model', ''))
            return {'success': False, 'error': str(e)}

    def _clean_form_values(self, values, Model):
        """ 
        Helper to sanitize incoming values from the mobile app 
        before passing them to Odoo's create/write methods.
        """
        clean_values = {}
        fields_info = Model.fields_get()
        
        for key, val in values.items():
            if key not in fields_info:
                continue
                
            field_type = fields_info[key].get('type')
            
            # Frontend sometimes sends empty strings for numbers or false
            if val == '' and field_type in ['integer', 'float', 'monetary', 'many2one', 'date', 'datetime']:
                clean_values[key] = False
                continue
                
            if field_type == 'many2one':
                # If it's a list/tuple like [1, "Admin"], extract just the ID
                if isinstance(val, (list, tuple)) and len(val) > 0:
                    clean_values[key] = val[0]
                elif isinstance(val, dict) and 'id' in val:
                    clean_values[key] = val['id']
                else:
                    clean_values[key] = val
            elif field_type in ['one2many', 'many2many']:
                # For now, we skip updating complex relations from the mobile app to ensure stability.
                # Only standard fields are updated in this iteration.
                pass
            else:
                clean_values[key] = val
                
        return clean_values

    @http.route('/mobile/model_fields', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def get_model_fields(self, **kwargs):
        """ Fetch the schema and structured layout for a given model's form view. """
        data = request.params or kwargs
        try:
            model = data.get('model')
            
            if not model:
                return {'success': False, 'error': 'Model is required'}
                
            Model = request.env[model]
            
            # 1. Get field definitions
            all_fields = Model.fields_get()
            
            # 2. Get the form view architecture
            views_data = Model.get_views([(False, 'form')])
            form_view = views_data.get('views', {}).get('form', {})
            arch = form_view.get('arch')
            
            exclude = ['create_uid', 'create_date', 'write_uid', 'write_date',
                        '__last_update', 'activity_ids', 'message_ids', 'message_follower_ids']
            seen_fields = set()
            
            def _get_invisible_expr(node):
                """
                Return the invisible expression for a node.
                Returns None if always visible, True if always hidden,
                or a string expression for dynamic visibility.
                """
                invisible = node.get('invisible')
                if not invisible:
                    # Check modifiers for static invisible (Odoo <= 16 style)
                    modifiers_str = node.get('modifiers', '{}')
                    try:
                        modifiers = json.loads(modifiers_str)
                        mod_invisible = modifiers.get('invisible')
                        if mod_invisible == True:
                            return True
                        if mod_invisible and isinstance(mod_invisible, list):
                            # Domain-style modifiers — convert to a string repr
                            return json.dumps(mod_invisible)
                    except:
                        pass
                    return None
                if invisible in ('1', 'True', 'true'):
                    return True  # Always hidden
                # Dynamic expression like "state != 'draft'"
                return invisible

            def _parse_node(node):
                """ Recursively parse an XML node into a layout structure. """
                tag = node.tag
                result = None
                
                # Check if node is always invisible (skip it)
                inv = _get_invisible_expr(node)
                if inv is True:
                    return None
                # inv is either None (always visible) or a string expression (dynamic)
                
                if tag == 'header':
                    buttons = []
                    for child in node:
                        if child.tag == 'button':
                            btn_inv = _get_invisible_expr(child)
                            if btn_inv is True:
                                continue
                            btn_name = child.get('name', '')
                            btn_string = child.get('string', btn_name)
                            btn_type = child.get('type', 'object')
                            btn_class = child.get('class', '')
                            btn_data = {
                                'type': 'button',
                                'name': btn_name,
                                'string': btn_string,
                                'btn_type': btn_type,
                                'btn_class': btn_class,
                            }
                            if btn_inv:
                                btn_data['invisible'] = btn_inv
                            buttons.append(btn_data)
                        elif child.tag == 'field':
                            fname = child.get('name')
                            if fname and fname in all_fields and fname not in exclude:
                                # Status widget field in header (e.g. state)
                                widget = child.get('widget', '')
                                field_data = {
                                    'type': 'status_field',
                                    'name': fname,
                                    'widget': widget,
                                }
                                field_inv = _get_invisible_expr(child)
                                if field_inv and field_inv is not True:
                                    field_data['invisible'] = field_inv
                                buttons.append(field_data)
                                seen_fields.add(fname)
                    if buttons:
                        result = {'type': 'header', 'children': buttons}
                
                elif tag == 'group':
                    children = []
                    for child in node:
                        parsed = _parse_node(child)
                        if parsed:
                            children.append(parsed)
                    if children:
                        result = {
                            'type': 'group',
                            'string': node.get('string', ''),
                            'children': children,
                        }

                elif tag == 'notebook':
                    pages = []
                    for child in node:
                        if child.tag == 'page':
                            page_inv = _get_invisible_expr(child)
                            if page_inv is True:
                                continue
                            page_children = []
                            for sub in child:
                                parsed = _parse_node(sub)
                                if parsed:
                                    page_children.append(parsed)
                            if page_children:
                                page_data = {
                                    'type': 'page',
                                    'string': child.get('string', 'Tab'),
                                    'children': page_children,
                                }
                                if page_inv:
                                    page_data['invisible'] = page_inv
                                pages.append(page_data)
                    if pages:
                        result = {'type': 'notebook', 'pages': pages}
                
                elif tag == 'separator':
                    result = {
                        'type': 'separator',
                        'string': node.get('string', ''),
                    }
                
                elif tag == 'button':
                    btn_name = node.get('name', '')
                    btn_string = node.get('string', btn_name)
                    btn_type = node.get('type', 'object')
                    btn_class = node.get('class', '')
                    
                    # Handle stat buttons (oe_stat_button with nested statinfo field)
                    is_stat = 'oe_stat_button' in btn_class
                    stat_field = None
                    if is_stat:
                        for child in node:
                            if child.tag == 'field':
                                child_widget = child.get('widget', '')
                                child_string = child.get('string', '')
                                child_name = child.get('name', '')
                                if child_widget == 'statinfo' and child_string:
                                    btn_string = child_string
                                    stat_field = child_name
                                    if child_name and child_name in all_fields:
                                        seen_fields.add(child_name)
                                    break
                    
                    result = {
                        'type': 'button',
                        'name': btn_name,
                        'string': btn_string,
                        'btn_type': btn_type,
                        'btn_class': btn_class,
                    }
                    if is_stat and stat_field:
                        result['is_stat_button'] = True
                        result['stat_field'] = stat_field
                    if inv:
                        result['invisible'] = inv
                
                elif tag == 'field':
                    fname = node.get('name')
                    if fname and fname in all_fields and fname not in exclude and fname not in seen_fields:
                        seen_fields.add(fname)
                        widget = node.get('widget', '')
                        result = {
                            'type': 'field',
                            'name': fname,
                            'widget': widget,
                        }
                        if inv:
                            result['invisible'] = inv
                            
                        statusbar_visible = node.get('statusbar_visible')
                        if statusbar_visible:
                            result['statusbar_visible'] = statusbar_visible
                            
                        # A field (like one2many) might have an inline <tree> or <form> child
                        children = []
                        for child in node:
                            parsed = _parse_node(child)
                            if parsed:
                                children.append(parsed)
                        if children:
                            result['children'] = children
                
                elif tag in ('sheet', 'form', 'div', 'footer', 'tree', 'kanban', 'table', 'tbody', 'tr', 'td', 'strong', 'span', 'center'):
                    # Container tags — recurse into children
                    children = []
                    for child in node:
                        parsed = _parse_node(child)
                        if parsed:
                            children.append(parsed)
                    if children or tag in ('tree', 'kanban'):
                        # Keep tree/kanban nodes identifiable even if they have 1 child or are empty
                        if tag in ('tree', 'kanban'):
                            result = {'type': tag, 'children': children}
                        elif len(children) == 1:
                            # Instead of flattening, keep table cells intact if they have padding or structure 
                            # we might want to respect, but for simplicity we flatten containers if they just hold 1 item.
                            # Except if it's a table/tr/td, we might want to group them, but the frontend only handles 'container'.
                            # To be safe and let frontend flow handle layout, we just return the child.
                            result = children[0]
                        else:
                            result = {'type': 'container', 'children': children}
                            
                elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                    children = []
                    for child in node:
                        parsed = _parse_node(child)
                        if parsed:
                            children.append(parsed)
                    
                    if children:
                        if len(children) == 1:
                            result = children[0]
                        else:
                            result = {'type': 'container', 'children': children}
                    elif node.text and node.text.strip():
                        # If heading has solid text and no fields, treat it as a separator
                        result = {
                            'type': 'separator',
                            'string': node.text.strip(),
                        }
                        
                elif tag == 'label':
                    # Skip labels entirely (frontend renders its own labels for fields),
                    # but if it contains elements, we probably shouldn't just drop them.
                    # Usually, <label for="field"> doesn't contain field definitions.
                    pass

                return result
            
            # Parse the XML arch
            layout = []
            if arch:
                import lxml.etree as etree
                try:
                    doc = etree.fromstring(arch)
                    for child in doc:
                        parsed = _parse_node(child)
                        if parsed:
                            layout.append(parsed)
                except Exception as xml_e:
                    _logger.warning("Failed to parse XML arch for model %s: %s", model, xml_e)
            
            # Build field schema dict for all fields referenced in the layout
            clean_fields = {}
            
            # Extract all explicit onchange and computed methods mapped by their trigger fields
            onchange_methods_map = {}
            try:
                # 1. Add @api.onchange methods
                for fname, funcs in getattr(Model, '_onchange_methods', {}).items():
                    onchange_methods_map[fname] = [f.__name__ for f in funcs if hasattr(f, '__name__')]

                # 2. Add @api.depends methods (computed fields)
                for fname, field_obj in Model._fields.items():
                    if hasattr(field_obj, 'depends') and field_obj.depends:
                        compute_func = getattr(field_obj, 'compute', None)
                        if isinstance(compute_func, str):
                            for dep in field_obj.depends:
                                trigger = dep.split('.')[0]
                                if trigger not in onchange_methods_map:
                                    onchange_methods_map[trigger] = []
                                if compute_func not in onchange_methods_map[trigger]:
                                    onchange_methods_map[trigger].append(compute_func)
            except Exception as e:
                _logger.warning("Could not determine onchange methods for %s: %s", model, e)
            
            for fname in seen_fields:
                if fname in all_fields:
                    finfo = all_fields[fname]
                    clean_fields[fname] = {
                        'type': finfo.get('type'),
                        'string': finfo.get('string'),
                        'required': finfo.get('required', False),
                        'readonly': finfo.get('readonly', False),
                        'selection': finfo.get('selection', []),
                        'help': finfo.get('help', ''),
                        'relation': finfo.get('relation', ''),
                        'has_onchange': len(onchange_methods_map.get(fname, [])) > 0,
                        'onchange_methods': onchange_methods_map.get(fname, []),
                    }
            
            # Fallback if layout is empty
            if not layout:
                fallback_exclude = exclude + ['id']
                field_order = [f for f in all_fields.keys() if f not in fallback_exclude][:30]
                for fname in field_order:
                    finfo = all_fields[fname]
                    clean_fields[fname] = {
                        'type': finfo.get('type'),
                        'string': finfo.get('string'),
                        'required': finfo.get('required', False),
                        'readonly': finfo.get('readonly', False),
                        'selection': finfo.get('selection', []),
                        'help': finfo.get('help', ''),
                        'relation': finfo.get('relation', ''),
                        'has_onchange': len(onchange_methods_map.get(fname, [])) > 0,
                        'onchange_methods': onchange_methods_map.get(fname, []),
                    }
                layout = [{'type': 'group', 'string': '', 'children': [{'type': 'field', 'name': f, 'widget': ''} for f in field_order]}]
            # import wdb;wdb.set_trace()
            return {
                'success': True,
                'fields': clean_fields,
                'layout': layout,
            }

        except Exception as e:
            _logger.exception("Error fetching fields for model: %s", data.get('model', ''))
            return {'success': False, 'error': str(e)}

    

    @http.route('/mobile/onchange', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def trigger_onchange(self, **kwargs):
        """
        Trigger Odoo's onchange mechanism for a model.
        This handles both @api.onchange and @api.depends (computed field) recomputation.

        Expected params:
            model: str - The model name (e.g., 'lerm.srf.sample')
            record_id: int - The record ID (0 for new records)
            values: dict - Current form field values
            field_name: str - The field that just changed (or list of fields)
            field_names: list - All field names present in the form view (for building onchange_spec)
        
        Returns:
            success: bool
            changes: dict - Field values that changed as a result of onchange
            domain: dict - Updated domains for relational fields (optional)
            warning: dict - Warning message to display (optional)
        """
        # import wdb;wdb.set_trace()
        data = request.params or kwargs
        try:
            model = data.get('model')
            record_id = data.get('record_id', 0)
            raw_values = data.get('values', {})
            field_name = data.get('field_name', '')
            field_names = data.get('field_names', [])

            if not model or not field_name:
                return {'success': False, 'error': 'model and field_name are required'}

            Model = request.env[model]
            all_fields = Model.fields_get()
            methods_to_call = data.get('methods_to_call', [])
            method_to_call = data.get('method_to_call')
            
            if method_to_call and not methods_to_call:
                methods_to_call = [method_to_call]

            # Clean values
            clean_values = {}
            for key, val in raw_values.items():
                if key not in all_fields:
                    continue
                field_type = all_fields[key].get('type')
                
                if field_type == 'many2one':
                    if isinstance(val, (list, tuple)) and len(val) > 0:
                        clean_values[key] = val[0]
                    elif isinstance(val, dict) and 'id' in val:
                        clean_values[key] = val['id']
                    elif val is None or val == '':
                        clean_values[key] = False
                    else:
                        clean_values[key] = val
                elif field_type in ('one2many', 'many2many'):
                    if isinstance(val, list):
                        ids = []
                        for item in val:
                            if isinstance(item, int):
                                ids.append(item)
                            elif isinstance(item, dict) and 'id' in item:
                                ids.append(item['id'])
                            elif isinstance(item, (list, tuple)) and len(item) > 0:
                                ids.append(item[0])
                        clean_values[key] = [(6, 0, ids)]
                    else:
                        clean_values[key] = val if val else [(6, 0, [])]
                elif val == '' and field_type in ('integer', 'float', 'monetary', 'date', 'datetime'):
                    clean_values[key] = False
                elif val is None:
                    clean_values[key] = False
                else:
                    clean_values[key] = val

            # Keep ID if present for initial record binding
            if record_id:
                origin_record = Model.browse(record_id)
                record = Model.new(clean_values, origin=origin_record)
            else:
                record = Model.new(clean_values)

            # Manually trigger methods
            if methods_to_call:
                for method_name in methods_to_call:
                    if hasattr(record, method_name):
                        try:
                            getattr(record, method_name)()
                        except Exception as e:
                            _logger.warning("Failed calling %s: %s", method_name, e)

            # Compute the changes by comparing with what was passed in
            changes = {}
            domain = {}
            warning = None

            for fname in all_fields:
                try:
                    fval = record[fname]
                    # Format recordset value to comparable types
                    field_type = all_fields[fname].get('type')
                    if field_type == 'many2one':
                        if fval and fval.id:
                            # if it changed from what was initially passed (which is an int)
                            if fval.id != clean_values.get(fname):
                                changes[fname] = [fval.id, fval.display_name]
                        elif not fval and clean_values.get(fname):
                             changes[fname] = False
                    elif field_type in ('one2many', 'many2many'):
                        new_ids = fval.ids
                        # Simple comparison for ids arrays
                        # clean_values has [(6,0,ids)] format
                        old_val = clean_values.get(fname)
                        old_ids = []
                        if isinstance(old_val, list) and len(old_val) > 0:
                            old_ids = old_val[0][2] if isinstance(old_val[0], (list, tuple)) and len(old_val[0]) == 3 else []
                        if set(new_ids) != set(old_ids):
                            changes[fname] = new_ids
                    else:
                        if fval != clean_values.get(fname):
                             # Dates etc need formatting but keeping simple
                             changes[fname] = fval
                except Exception:
                    continue

            return {
                'success': True,
                'changes': changes,
                'domain': domain,
                'warning': warning,
            }

        except Exception as e:
            _logger.exception("Error triggering onchange for model %s, field %s", data.get('model', ''), data.get('field_name', ''))
            return {'success': False, 'error': str(e)}


    @http.route('/mobile/render_pdf', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def mobile_render_pdf(self, **kwargs):
        """
        Generates a PDF report and returns it as base64 for the mobile app.
        Uses JSON-RPC POST (same auth as all other mobile endpoints).
        """
        try:
            import base64
            data = request.params or kwargs
            report_name = data.get('report_name')
            record_id = int(data.get('id', 0))
            model_name = data.get('model_name', '')
            report_data = data.get('data', {})

            if not report_name or not record_id:
                return {'success': False, 'error': 'report_name and id are required'}

            context = dict(request.env.context)
            context.update({
                'active_id': record_id,
                'active_ids': [record_id],
                'active_model': model_name
            })

            # Inject context into data so _get_report_values can access data['context']
            if isinstance(report_data, dict) and 'context' not in report_data:
                report_data['context'] = context

            report_sudo = request.env['ir.actions.report'].sudo()._get_report_from_name(report_name)
            if not report_sudo:
                _logger.warning("Mobile PDF: _get_report_from_name returned nothing for %s, trying search", report_name)
                report_sudo = request.env['ir.actions.report'].sudo().search([('report_name', '=', report_name)], limit=1)
            if not report_sudo:
                return {'success': False, 'error': f'Report not found: {report_name}'}

            # Render the PDF server-side
            pdf_content, ext = report_sudo.with_context(context)._render_qweb_pdf(report_name, [record_id], data=report_data)

            filename = "%s_%s.pdf" % (report_name.replace('.', '_'), record_id)
            pdf_base64 = base64.b64encode(pdf_content).decode('utf-8')

            return {
                'success': True,
                'filename': filename,
                'pdf_base64': pdf_base64,
            }
        except Exception as e:
            _logger.exception("Error rendering mobile PDF for report %s", data.get('report_name', ''))
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/call_button', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def call_button(self, **kwargs):
        """
        Call a button method on a record.
        Expects: model, id, method, and optionally context.
        """
        data = request.params or kwargs
        try:
            model = data.get('model')
            record_id = data.get('id')
            method = data.get('method')
            context = data.get('context', {})

            if not model or not record_id or not method:
                return {'success': False, 'error': 'Model, ID, and method are required'}

            Model = request.env[model]
            if context:
                Model = Model.with_context(**context)

            record = Model.browse(int(record_id))
            if not record.exists():
                return {'success': False, 'error': 'Record not found'}

            # Call the method
            result = getattr(record, method)()

            # If the method returns a dict (like an action), pass it through
            if isinstance(result, dict):
                # For mobile webview, if an action returns a form without a res_id but with context,
                # we need to pre-create the record so the mobile app has an ID to navigate to.
                if result.get('type') == 'ir.actions.act_window' and not result.get('res_id') and result.get('context'):
                    try:
                        ctx = result['context']
                        new_record = request.env[result['res_model']].with_context(**ctx).create({})
                        result['res_id'] = new_record.id
                        # Link back to the ELN if this was the open_product_based_form action
                        if method == 'open_product_based_form' and model == 'lerm.eln':
                            record.write({'model_id': new_record.id})
                    except Exception as e:
                        _logger.error("Failed to pre-create record for mobile action: %s", e)
                return {'success': True, **result}

            return {'success': True, 'message': f'{method} executed successfully'}

        except Exception as e:
            _logger.exception("Error calling button %s on %s(%s)", data.get('method', ''), data.get('model', ''), data.get('id', ''))
            return {'success': False, 'error': str(e)}

    @http.route('/mobile/allot_sample', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def allot_sample_mobile(self, **kwargs):
        """
        Mobile-specific endpoint to allot or re-allot a sample.
        Handles the full wizard creation + execution in a single call.
        Expects: sample_id, technician_id, is_reallocation (bool)
        """
        data = request.params or kwargs
        try:
            sample_id = data.get('sample_id')
            technician_id = data.get('technician_id')
            is_reallocation = data.get('is_reallocation', False)

            if not sample_id or not technician_id:
                return {'success': False, 'error': 'sample_id and technician_id are required'}

            sample = request.env['lerm.srf.sample'].browse(int(sample_id))
            if not sample.exists():
                return {'success': False, 'error': 'Sample not found'}

            ctx = dict(request.env.context)
            ctx.update({
                'active_ids': [sample.id],
                'active_id': sample.id,
                'is_reallocation': is_reallocation,
            })

            if is_reallocation:
                # Create reallocation wizard and execute
                wizard = request.env['sample.reallocation.wizard'].with_context(**ctx).create({
                    'allocation_type': 'sample',
                    'technicians': int(technician_id),
                })
                wizard.with_context(**ctx).reallocate_current_sample()
            else:
                # Create allotment wizard and execute
                wizard = request.env['sample.allotment.wizard'].with_context(**ctx).create({
                    'allocation_type': 'sample',
                    'technicians': int(technician_id),
                })
                wizard.with_context(**ctx).allot_sample()

            return {'success': True, 'message': 'Sample allotted successfully'}

        except Exception as e:
            _logger.exception("Error in mobile allot_sample for sample %s", data.get('sample_id', ''))
            return {'success': False, 'error': str(e)}

    # ──────────────────────────────────────────────────────────────────────────
    # FTP Upload/Download for Mobile
    # ──────────────────────────────────────────────────────────────────────────

    def _get_ftp_remote_path_info(self, ftp_storage, model_name, record):
        """
        Build the SFTP remote directory path and upload path prefix for a given record.
        Mirrors the directory structure from ftp_storage wizard.
        Returns: (remote_dir_parts, upload_path_prefix)
            remote_dir_parts: list of directory path components to create
            upload_path_prefix: string prefix for the final upload path stored on the record
        """
        base_dir = "/home/%s" % ftp_storage.name

        if model_name == 'lerm.civil.srf':
            srf_id = record.srf_id if record.srf_id else str(record.id)
            srf_id = srf_id.replace("/", "").replace("-", "")
            remote_dir = "%s/%s" % (base_dir, srf_id)
            return [base_dir, remote_dir], "%s/%s" % (ftp_storage.name, srf_id)

        elif model_name == 'lerm.srf.sample':
            srf_id = record.srf_id.srf_id.replace("/", "").replace("-", "")
            sample_id = record.kes_no.replace("/", "-")
            remote_dir = "%s/%s" % (base_dir, srf_id)
            sample_dir = "%s/%s" % (remote_dir, sample_id)
            return [base_dir, remote_dir, sample_dir], "%s/%s/%s" % (ftp_storage.name, srf_id, sample_id)

        elif model_name == 'lerm.eln':
            srf_id = record.sample_id.srf_id.srf_id.replace("/", "").replace("-", "")
            sample_id = record.sample_id.kes_no.replace("/", "-")
            eln_id = record.eln_id
            remote_dir = "%s/%s" % (base_dir, srf_id)
            sample_dir = "%s/%s" % (remote_dir, sample_id)
            eln_dir = "%s/%s" % (sample_dir, eln_id)
            return [base_dir, remote_dir, sample_dir, eln_dir], "%s/%s/%s/%s" % (ftp_storage.name, srf_id, sample_id, eln_id)

        else:
            raise Exception("Unsupported model for FTP upload: %s" % model_name)

    @http.route('/mobile/ftp_upload', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def mobile_ftp_upload(self, **kwargs):
        """
        Upload a file to the SFTP server from the mobile app.
        Params:
            model: str - target model (lerm.civil.srf, lerm.srf.sample, lerm.eln)
            id: int - record ID
            field_name: str - field to store the path (report_path, datasheet_path, etc.)
            file_data: str - base64 encoded file content
            file_name: str - original filename
        """
        import paramiko
        import base64
        from io import BytesIO

        data = request.params or kwargs
        transport = None
        sftp = None

        try:
            model_name = data.get('model')
            record_id = data.get('id')
            field_name = data.get('field_name')
            file_data_b64 = data.get('file_data')
            file_name = data.get('file_name')

            if not all([model_name, record_id, field_name, file_data_b64, file_name]):
                return {'success': False, 'error': 'Missing required parameters (model, id, field_name, file_data, file_name)'}

            # Get active FTP storage configuration
            ftp_storage = request.env['ftp.storage'].sudo().search([('active', '=', True)], limit=1)
            if not ftp_storage:
                return {'success': False, 'error': 'No active FTP storage configuration found'}

            if not ftp_storage.host or not ftp_storage.username:
                return {'success': False, 'error': 'FTP storage host or username not configured'}

            # Fetch the record
            Model = request.env[model_name].sudo()
            record = Model.browse(int(record_id))
            if not record.exists():
                return {'success': False, 'error': 'Record not found'}

            # Build remote directory path
            dir_parts, path_prefix = self._get_ftp_remote_path_info(ftp_storage, model_name, record)

            # Connect to SFTP
            transport = paramiko.Transport((ftp_storage.host, ftp_storage.port or 22))
            transport.banner_timeout = 60
            transport.connect(username=ftp_storage.username, password=ftp_storage.password)
            sftp = paramiko.SFTPClient.from_transport(transport)

            # Create directory structure
            for dir_path in dir_parts:
                try:
                    sftp.stat(dir_path)
                except FileNotFoundError:
                    sftp.mkdir(dir_path)
                    sftp.chmod(dir_path, 0o755)

            # Decode file data and upload
            file_bytes = base64.b64decode(file_data_b64)
            clean_file_name = file_name.replace(" ", "_")
            remote_path = "%s/%s" % (dir_parts[-1], clean_file_name)

            with BytesIO(file_bytes) as file_obj:
                sftp.putfo(file_obj, remote_path)
            sftp.chmod(remote_path, 0o644)

            # Save the path on the record
            upload_path = "%s/%s" % (path_prefix, clean_file_name)
            record.write({field_name: upload_path})

            _logger.info("Mobile FTP Upload: %s -> %s (field: %s)", model_name, remote_path, field_name)

            return {
                'success': True,
                'path': upload_path,
                'message': 'File uploaded successfully to %s' % remote_path,
            }

        except Exception as e:
            _logger.exception("Error in mobile FTP upload: model=%s, id=%s", data.get('model', ''), data.get('id', ''))
            return {'success': False, 'error': str(e)}
        finally:
            if sftp:
                sftp.close()
            if transport:
                transport.close()

    @http.route('/mobile/ftp_download', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def mobile_ftp_download(self, **kwargs):
        """
        Download a file from the SFTP server and return as base64.
        Params:
            model: str - target model
            id: int - record ID
            field_name: str - field containing the SFTP path
        """
        import paramiko
        import base64
        from io import BytesIO

        data = request.params or kwargs
        transport = None
        sftp = None

        try:
            model_name = data.get('model')
            record_id = data.get('id')
            field_name = data.get('field_name')

            if not all([model_name, record_id, field_name]):
                return {'success': False, 'error': 'Missing required parameters (model, id, field_name)'}

            # Get active FTP storage configuration
            ftp_storage = request.env['ftp.storage'].sudo().search([('active', '=', True)], limit=1)
            if not ftp_storage:
                return {'success': False, 'error': 'No active FTP storage configuration found'}

            # Fetch the record and the stored path
            Model = request.env[model_name].sudo()
            record = Model.browse(int(record_id))
            if not record.exists():
                return {'success': False, 'error': 'Record not found'}

            file_path = getattr(record, field_name, None)
            if not file_path:
                return {'success': False, 'error': 'No file uploaded for this field'}

            # Build remote path
            base_dir = "/home/%s" % ftp_storage.name
            # file_path is stored as: ftp_name/srf_id/sample_id/file.jpg
            # The actual remote path is: /home/ftp_name/srf_id/sample_id/file.jpg
            # Since file_path already starts with ftp_storage.name, we need /home/ + file_path
            remote_path = "/home/%s" % file_path

            # Connect to SFTP
            transport = paramiko.Transport((ftp_storage.host, ftp_storage.port or 22))
            transport.banner_timeout = 60
            transport.connect(username=ftp_storage.username, password=ftp_storage.password)
            sftp = paramiko.SFTPClient.from_transport(transport)

            # Download file
            buffer = BytesIO()
            sftp.getfo(remote_path, buffer)
            buffer.seek(0)
            file_base64 = base64.b64encode(buffer.read()).decode('utf-8')

            _logger.info("Mobile FTP Download: %s -> %s", model_name, remote_path)

            return {
                'success': True,
                'file_base64': file_base64,
                'file_name': file_path.split('/')[-1],
            }

        except Exception as e:
            _logger.exception("Error in mobile FTP download: model=%s, id=%s", data.get('model', ''), data.get('id', ''))
            return {'success': False, 'error': str(e)}
        finally:
            if sftp:
                sftp.close()
            if transport:
                transport.close()

