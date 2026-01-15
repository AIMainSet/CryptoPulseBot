import os

# Переопределяем переменные окружения перед загрузкой конфига
os.environ['PARALLEL_PAIRS'] = '15'
os.environ['MAX_MARKET_PAIRS'] = '1000'
os.environ['MAX_ANALYSIS_PAIRS'] = '500'
os.environ['MIN_VOLUME_USDT'] = '0'
os.environ['SCAN_ENTIRE_MARKET'] = 'true'