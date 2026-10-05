# -*- coding: utf-8 -*-
import base64
import logging
from odoo import http
from odoo.http import request, Response

_logger = logging.getLogger(__name__)


class LebSouqMediaController(http.Controller):
    """Public HTTP media controller to serve uploaded merchant logos and banners

    directly to the Next.js storefront without requiring session authentication.
    """

    @http.route([
        '/api/v1/stores/<int:company_id>/logo',
        '/api/v1/stores/<int:company_id>/banner',
    ], type='http', auth='public', methods=['GET'], csrf=False)
    def get_store_media(self, company_id, **kwargs):
        endpoint = request.httprequest.path
        is_banner = endpoint.endswith('/banner')
        field_name = 'store_banner' if is_banner else 'store_logo'

        company = request.env['res.company'].sudo().browse(company_id).exists()
        if not company:
            return Response("Store not found", status=404)

        raw_data = getattr(company, field_name)
        if not raw_data:
            # If store_logo is empty, fallback to native company.logo
            if not is_banner and company.logo:
                raw_data = company.logo
            else:
                return Response("Image not found", status=404)

        try:
            image_data = base64.b64decode(raw_data)
        except Exception as exc:
            _logger.warning("Failed to decode media for company %s: %s", company_id, exc)
            return Response("Corrupt image data", status=500)

        # Detect content type from magic bytes
        content_type = 'image/png'
        if image_data.startswith(b'\xff\xd8\xff'):
            content_type = 'image/jpeg'
        elif image_data.startswith(b'GIF8'):
            content_type = 'image/gif'
        elif image_data.startswith(b'RIFF') and b'WEBP' in image_data[:16]:
            content_type = 'image/webp'
        elif image_data.startswith(b'<svg') or b'<svg' in image_data[:100]:
            content_type = 'image/svg+xml'

        headers = [
            ('Content-Type', content_type),
            ('Content-Length', str(len(image_data))),
            ('Cache-Control', 'public, max-age=86400'),
            ('Access-Control-Allow-Origin', '*'),
        ]
        return Response(image_data, headers=headers, status=200)
