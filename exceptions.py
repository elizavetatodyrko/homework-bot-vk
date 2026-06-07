"""Пользовательские исключения для бота проверки домашних работ."""


class APIResponseError(Exception):
    """Ошибка при запросе к API Практикум Домашка."""


class MissingHomeworkKeyError(Exception):
    """Отсутствует ожидаемый ключ в ответе API."""


class UnexpectedHomeworkStatus(Exception):
    """В ответе API обнаружен неизвестный статус домашней работы."""


class VKSendMessageError(Exception):
    """Ошибка при отправке сообщения через VK API."""