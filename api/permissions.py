"""Права доступа уровня объекта для API.

``permissions.BasePermission`` умеет проверять права двумя способами:

* ``has_permission(request, view)`` — «можно ли вообще дёргать этот URL»;
* ``has_object_permission(request, view, obj)`` — «можно ли трогать
  именно этот объект» (вызывается только для detail-роутов).

Пример ниже — готовый образец, писать ничего не нужно. Он пригодится,
когда появится редактирование своих отзывов: читать могут все,
менять — только автор.
"""

from __future__ import annotations

from typing import Any

from rest_framework import permissions
from rest_framework.request import Request
from rest_framework.views import APIView


class IsOwnerOrReadOnly(permissions.BasePermission):
    """Читать можно всем, менять — только владельцу объекта.

    Владелец определяется по полю ``user``. Если у модели поле называется
    иначе (например, ``author``), проще задать ``owner_field`` в наследнике.
    """

    owner_field = "user"

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: Any,
    ) -> bool:
        """Проверяет владельца для небезопасных методов."""
        if request.method in permissions.SAFE_METHODS:
            return True
        owner = getattr(obj, self.owner_field, None)
        return owner == request.user
