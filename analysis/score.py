# analysis/score.py
from typing import Dict, Any
import math

class SignalScorer:
    """Класс для расчета рейтинга сигнала с учетом тренда и OI"""
    
    def calculate_score_with_trend(self, 
                                   signal: Dict[str, Any],
                                   funding_trend: Dict[str, Any],
                                   oi_score: int) -> int:
        """
        Расчет рейтинга с учетом тренда funding и OI
        
        Args:
            signal: Данные сигнала
            funding_trend: Анализ тренда funding
            oi_score: OI score
            
        Returns:
            Рейтинг от 0 до 100
        """
        score = 0
        weights = {
            'funding': 25,
            'profit': 20,
            'trend': 25,      # ← НОВЫЙ ВЕС для тренда
            'time': 10,
            'apr': 10,
            'volume': 5,
            'spread': 3,
            'oi': 2
        }
        
        # 1. Funding rate (макс 25 баллов)
        funding = abs(signal.get('funding_rate', 0))
        funding_score = min(funding * 1000, 25)
        score += funding_score * (weights['funding'] / 25)
        
        # 2. Чистая прибыль (макс 20 баллов)
        net_profit = signal.get('net_profit', 0)
        if net_profit > 0:
            profit_score = min(math.log10(net_profit + 1) * 8, 20)
        else:
            profit_score = 0
        score += profit_score * (weights['profit'] / 20)
        
        # 3. ТРЕНД FUNDING (макс 25 баллов) - САМЫЙ ВАЖНЫЙ
        trend_score = 0
        if funding_trend.get('is_positive'):
            # Тренд растет - отлично!
            trend_score = 15 + (funding_trend.get('strength', 0) * 0.1)
            if funding_trend.get('trend') == 'up':
                trend_score += 5  # Бонус за рост
        elif funding_trend.get('trend') == 'stable':
            trend_score = 10
        else:
            trend_score = 5  # Падает - плохо
            
        trend_score = min(trend_score, 25)
        score += trend_score * (weights['trend'] / 25)
        
        # 4. Время до funding (макс 10 баллов)
        time_until = signal.get('time_until', 0)
        minutes = time_until / 60
        
        if 2 <= minutes <= 5:
            time_score = 10  # Идеальное время
        elif 5 <= minutes <= 10:
            time_score = 8
        elif 10 <= minutes <= 15:
            time_score = 6
        elif 15 <= minutes <= 20:
            time_score = 4
        elif 20 <= minutes <= 30:
            time_score = 2
        else:
            time_score = 0
        score += time_score * (weights['time'] / 10)
        
        # 5. APR (макс 10 баллов)
        apr = abs(signal.get('apr', 0))
        if apr > 0:
            apr_score = min(apr / 20, 10)  # 200% APR = 10 баллов
        else:
            apr_score = 0
        score += apr_score * (weights['apr'] / 10)
        
        # 6. Объем (макс 5 баллов)
        volume = signal.get('volume', 0)
        if volume > 100_000_000:
            volume_score = 5
        elif volume > 50_000_000:
            volume_score = 4
        elif volume > 20_000_000:
            volume_score = 3
        elif volume > 10_000_000:
            volume_score = 2
        else:
            volume_score = 1
        score += volume_score * (weights['volume'] / 5)
        
        # 7. Спред (макс 3 балла)
        spread = abs(signal.get('spread', 0))
        if spread < 0.0005:
            spread_score = 3
        elif spread < 0.001:
            spread_score = 2
        elif spread < 0.0015:
            spread_score = 1
        else:
            spread_score = 0
        score += spread_score * (weights['spread'] / 3)
        
        # 8. OI (макс 2 балла)
        oi_score = min(oi_score / 50, 2)  # 100 баллов OI = 2 балла к рейтингу
        score += oi_score * (weights['oi'] / 2)
        
        # Округляем и ограничиваем
        score = min(int(score), 100)
        
        return score
        
    def get_recommendation_with_trend(self, 
                                      signal: Dict[str, Any],
                                      funding_trend: Dict[str, Any]) -> str:
        """
        Получение рекомендации с учетом тренда
        """
        score = signal.get('score', 0)
        trend = funding_trend.get('trend', 'unknown')
        time_minutes = signal.get('time_until_minutes', 0)
        
        # Рекомендация на основе рейтинга
        if score >= 80:
            base_recommendation = "✅ СИЛЬНЫЙ СИГНАЛ"
        elif score >= 60:
            base_recommendation = "🟡 ХОРОШИЙ СИГНАЛ"
        elif score >= 40:
            base_recommendation = "🟠 СРЕДНИЙ СИГНАЛ"
        else:
            base_recommendation = "🔴 СЛАБЫЙ СИГНАЛ"
            
        # Дополняем информацией о тренде
        trend_note = ""
        if trend == 'up':
            trend_note = "📈 Funding растет - отличный момент!"
        elif trend == 'down':
            trend_note = "📉 Funding падает - будьте осторожны"
        elif trend == 'stable':
            trend_note = "➡️ Funding стабилен"
            
        # Рекомендация по времени входа
        time_note = ""
        if 2 <= time_minutes <= 5:
            time_note = "⏰ ЛУЧШЕЕ ВРЕМЯ ДЛЯ ВХОДА!"
        elif 5 <= time_minutes <= 10:
            time_note = "⏰ Хорошее время для входа"
        elif 10 <= time_minutes <= 15:
            time_note = "⏰ Можно войти"
        elif 15 <= time_minutes <= 30:
            time_note = f"⏰ Вход через {int(time_minutes)} минут"
            
        return f"{base_recommendation}\n{trend_note}\n{time_note}"
        
    def get_grade(self, score: int) -> str:
        """Получение оценки"""
        if score >= 90:
            return 'A+'
        elif score >= 80:
            return 'A'
        elif score >= 70:
            return 'B'
        elif score >= 60:
            return 'C'
        elif score >= 40:
            return 'D'
        else:
            return 'F'