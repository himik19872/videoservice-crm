"""Пагинация API.

По умолчанию DRF отдаёт фиксированные 100 записей и игнорирует `page_size`
из запроса. Из-за этого фронтенд не мог запросить, например, 15 заявок на
страницу, а некоторые экраны молча получали только первые 100 строк.
"""

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = 'page_size'
    max_page_size = 1000
