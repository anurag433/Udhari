import csv
from decimal import Decimal
from io import TextIOWrapper
from tempfile import SpooledTemporaryFile
from itertools import chain
from django.http import FileResponse
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import landscape, A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
from xml.sax.saxutils import escape
from .common import require

def report(group, items, params):
    fmt = params.get('format', 'csv')
    require(fmt in ('csv', 'pdf'), 'Choose CSV or PDF.')
    headers = ['Date', 'Type', 'Title', 'Payer', 'Amount (INR)', 'Status', 'Record ID', 'Expense ID']
    rows = ([x['date'], x['type'], x['title'], x['payer'], str(Decimal(x['amount_paise']) / 100), x['status'], x['id'], x['expense_id']] for x in items)
    meta = [group.name, 'INR', params.get('from') or 'Beginning', params.get('to') or 'Today', timezone.localtime().isoformat(timespec='seconds')]
    buffer = SpooledTemporaryFile(max_size=1048576)
    if fmt == 'csv':
        stream = TextIOWrapper(buffer, encoding='utf-8-sig', newline='')
        writer = csv.writer(stream)
        writer.writerow(['Group', 'Currency', 'From', 'To', 'Generated'])
        for row in chain([meta, headers], rows):
            writer.writerow(["'" + v if v.lstrip().startswith(('=', '+', '-', '@')) or v.startswith(('\t', '\r', '\n')) else v for v in row])
        stream.flush()
        stream.detach()
    else:
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=24, rightMargin=24)
        styles = getSampleStyleSheet()
        style = styles['BodyText'].clone('cell')
        style.fontSize = 8
        style.leading = 10
        table = Table(
            [[Paragraph(escape(v), style) for v in row] for row in [headers, *rows]],
            colWidths=[59, 53, 140, 83, 65, 58, 161, 161],
            repeatRows=1,
        )
        table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#dcece1')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.lightgrey)]))
        doc.build([Paragraph('Udhari | Group ledger', styles['Title']), Paragraph(escape(' | '.join(meta)), styles['Normal']), Spacer(1, 12), table])
    buffer.seek(0)
    response = FileResponse(buffer, content_type='application/pdf' if fmt == 'pdf' else 'text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="udhari-{group.pk}.{fmt}"'
    response['Cache-Control'] = 'private, no-store'
    return response
