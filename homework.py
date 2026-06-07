import logging
import sys
import time

import requests
import vk_api
from dotenv import load_dotenv
import os

from exceptions import (
    APIResponseError,
    MissingHomeworkKeyError,
    UnexpectedHomeworkStatus,
    VKSendMessageError,
)

load_dotenv()


PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN = os.getenv('VK_TOKEN')
VK_USER_ID = os.getenv('VK_USER_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def check_tokens() -> bool:
    """Проверяет наличие всех обязательных переменных окружения.

    Returns:
        True, если все переменные присутствуют.

    Raises:
        SystemExit: если хотя бы одна переменная отсутствует.
    """
    required = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'VK_TOKEN': VK_TOKEN,
        'VK_USER_ID': VK_USER_ID,
    }
    all_present = True
    for name, value in required.items():
        if not value:
            logger.critical(
                "Отсутствует обязательная переменная окружения: '%s'\n"
                'Программа принудительно остановлена.',
                name,
            )
            all_present = False
    return all_present


def send_message(vk, message: str) -> None:
    """Отправляет сообщение пользователю VK.

    Args:
        vk: экземпляр VkApiMethod для выполнения вызовов API.
        message: текст отправляемого сообщения.

    Raises:
        VKSendMessageError: если отправка сообщения завершилась ошибкой.
    """
    try:
        vk.messages.send(
            user_id=VK_USER_ID,
            message=message,
            random_id=int(time.time() * 1000),
        )
        logger.debug('Бот отправил сообщение: "%s"', message)
    except Exception as error:
        raise VKSendMessageError(
            f'Сбой при отправке сообщения в VK: {error}'
        ) from error


def get_api_answer(timestamp: int) -> dict:
    """Делает запрос к API Практикум Домашка.

    Args:
        timestamp: временная метка начала периода для запроса.

    Returns:
        Ответ API, приведённый к типам данных Python (dict).

    Raises:
        APIResponseError: если эндпоинт недоступен или вернул не 200.
    """
    params = {'from_date': timestamp}
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=params)
    except requests.RequestException as error:
        raise APIResponseError(
            f'Эндпоинт {ENDPOINT} недоступен. Ошибка: {error}'
        ) from error

    if response.status_code != 200:
        raise APIResponseError(
            f'Эндпоинт {ENDPOINT} недоступен. '
            f'Код ответа API: {response.status_code}'
        )

    return response.json()


def check_response(response: dict) -> list:
    """Проверяет ответ API на соответствие ожидаемой структуре.

    Args:
        response: ответ API, приведённый к типам данных Python.

    Returns:
        Список домашних работ из ответа API.

    Raises:
        TypeError: если response не является словарём или homeworks не список.
        MissingHomeworkKeyError: если в ответе отсутствуют ожидаемые ключи.
    """
    if not isinstance(response, dict):
        raise TypeError(
            f'Ответ API должен быть словарём, получен {type(response).__name__}'
        )

    if 'homeworks' not in response:
        raise MissingHomeworkKeyError(
            'В ответе API отсутствует ключ "homeworks"'
        )

    if 'current_date' not in response:
        raise MissingHomeworkKeyError(
            'В ответе API отсутствует ключ "current_date"'
        )

    homeworks = response['homeworks']
    if not isinstance(homeworks, list):
        raise TypeError(
            f'Значение "homeworks" должно быть списком, '
            f'получен {type(homeworks).__name__}'
        )

    return homeworks


def parse_status(homework: dict) -> str:
    """Извлекает и формирует строку со статусом домашней работы.

    Args:
        homework: словарь с информацией об одной домашней работе.

    Returns:
        Строка с именем работы и вердиктом для отправки в VK.

    Raises:
        MissingHomeworkKeyError: если в словаре нет ключа 'homework_name'.
        UnexpectedHomeworkStatus: если статус работы неизвестен.
    """
    if 'homework_name' not in homework:
        raise MissingHomeworkKeyError(
            'В ответе API отсутствует ключ "homework_name"'
        )

    homework_name = homework['homework_name']
    status = homework.get('status')

    if status not in HOMEWORK_VERDICTS:
        raise UnexpectedHomeworkStatus(
            f'Неожиданный статус домашней работы: "{status}"'
        )

    verdict = HOMEWORK_VERDICTS[status]
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        sys.exit(1)

    # Создаем сессию для бота
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    timestamp = int(time.time())
    last_error_message: str | None = None

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)

            if not homeworks:
                logger.debug('Нет новых статусов домашних работ.')
            else:
                message = parse_status(homeworks[0])
                send_message(vk, message)
                last_error_message = None

            timestamp = response.get('current_date', timestamp)

        except VKSendMessageError as error:
            logger.error(error)

        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            logger.error(message)
            if message != last_error_message:
                try:
                    send_message(vk, message)
                    last_error_message = message
                except VKSendMessageError as send_err:
                    logger.error(
                        'Не удалось отправить сообщение об ошибке в VK: %s',
                        send_err,
                    )

        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    main()
