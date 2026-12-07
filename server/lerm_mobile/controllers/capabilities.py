# -*- coding: utf-8 -*-
from odoo import http
from odoo.http import request

from .features import CONTRACT_VERSION, detect_features


class MobileCapabilitiesController(http.Controller):

    @http.route('/mobile/capabilities', type='json', auth='user', methods=['POST'], csrf=False, cors='*')
    def capabilities(self, **kwargs):
        """The contract version this server speaks and which features it supports.

        Computed on every request from what this lab's code provides right now.
        """
        served = {rule.rule for rule in request.env['ir.http'].routing_map().iter_rules()}
        return {
            'success': True,
            'contract_version': CONTRACT_VERSION,
            'features': detect_features(request.env, served),
        }
