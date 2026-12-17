/*
 * The fictional sample. Every number here is invented ("points", not BTC
 * quotes) and nothing is read from a market feed. Keys are field ids:
 * "<## section>::<label>" ("<## section>::" for bare bullets).
 */
(function (root) {
  'use strict';
  var NOTE = 'Invented example for this demo. Not a real chart, not advice.';
  root.MSN_SAMPLE = {
    meta: { symbol: 'BTC', timeframe: '4H', date: '2026-01-15' },
    values: {
      'wyckoff': {
        'Market Phase::Phase': 'Re-accumulation',
        'Market Phase::Characteristics observed': 'Sideways range after an advance. Dips are shallow and sellers fade quickly.',
        'Structure & Price Action::Key swing points': 'Range low 100.0, range high 112.5, spring low 97.8',
        'Structure & Price Action::Volume behavior': 'Rises on rallies, dries up on pullbacks',
        'Structure & Price Action::Effort vs Result': 'Big effort on the last rally produced a clean push above the midpoint',
        'Key Levels::Support / Resistance': '100.0 support, 112.5 resistance',
        'Key Levels::Springs / Upthrusts': 'Brief dip to 97.8 that closed back inside the range',
        'Key Levels::Sign of Strength / Weakness': 'One wide up bar on high volume through 108.0',
        'Bias & Plan::Current bias': 'Mildly bullish while price holds above 100.0',
        'Bias & Plan::Invalidation level': '4H close below 97.0',
        'Bias & Plan::Notes': NOTE
      },
      'price-action': {
        'Candlestick Context::Pattern': 'Bullish engulfing after a two-bar pullback',
        'Candlestick Context::Location': 'Right on the 100.0 support shelf',
        'Candlestick Context::Confirmation': 'Next candle closed above the engulfing high',
        'Key Levels::Horizontal levels': '100.0, 106.0, 112.5',
        'Key Levels::Trendlines / channels': 'Rising channel from the 92.0 low',
        'Key Levels::Previous day / week levels': 'Prior day high 107.4, prior week low 98.6',
        'Market Context::Higher timeframe bias': 'Daily higher lows, bias up',
        'Market Context::Session behavior': 'Quiet range overnight, expansion at the open',
        'Market Context::News / events': 'None. This is a made-up example.',
        'Trade Idea::Setup': 'Paper long on a retest of the engulfing candle',
        'Trade Idea::Entry zone': '103.5 to 104.5',
        'Trade Idea::Stop / Target': 'Stop 99.0, target 112.5',
        'Trade Idea::Notes': NOTE
      },
      'minimal': {
        'Observation::': 'Price is holding a 100.0 to 112.5 range after an advance.',
        'Levels::': 'Support 100.0, resistance 112.5, midpoint 106.2',
        'Bias::': 'Mildly bullish above 100.0, neutral inside the range.',
        'Notes::': NOTE
      }
    }
  };
})(typeof self !== 'undefined' ? self : globalThis);
if (typeof module === 'object' && module.exports) { module.exports = globalThis.MSN_SAMPLE; }
