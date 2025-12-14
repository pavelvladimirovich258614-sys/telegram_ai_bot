#!/usr/bin/env python3
"""
Run script for the Telegram AI Bot with automatic restart on ANY errors.

The bot is designed to be "unkillable" - it will restart on any failure
and only stop on explicit KeyboardInterrupt (Ctrl+C).
"""
import asyncio
import sys
import traceback
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))


def reset_bot_modules():
    """Reset ALL bot imports to ensure fresh state on restart."""
    modules_to_remove = [key for key in list(sys.modules.keys()) if key.startswith('bot.')]
    for mod in modules_to_remove:
        del sys.modules[mod]


async def run_with_retry(max_retries: int = 100, base_delay: float = 5.0):
    """
    Run the bot with automatic restart on ANY errors.
    
    Uses exponential backoff for retries, max 5 minutes between attempts.
    The bot will keep trying to restart until max_retries is reached.
    
    Design philosophy: The bot should NEVER die permanently.
    Even on critical errors, it restarts after a delay.
    """
    from loguru import logger

    retries = 0
    consecutive_fast_failures = 0

    while retries < max_retries:
        try:
            # Reset modules before import to ensure clean state
            if retries > 0:
                reset_bot_modules()
            
            from bot.main import main
            
            # Reset consecutive failures on successful start
            consecutive_fast_failures = 0
            
            await main()
            
            # If main() exits normally (e.g., graceful shutdown), don't retry
            logger.info("Bot stopped normally")
            break

        except KeyboardInterrupt:
            logger.info("Bot stopped by user (Ctrl+C)")
            break

        except SystemExit as e:
            # Explicit exit request - respect it
            logger.info(f"Bot requested exit with code {e.code}")
            sys.exit(e.code)

        except Exception as e:
            retries += 1
            error_type = type(e).__name__
            error_str = str(e).lower()

            # Classify error for logging
            network_errors = [
                "cannot connect", "connection refused", "connection reset",
                "network unreachable", "timeout", "ssl", "getaddrinfo",
                "name resolution", "temporary failure", "server disconnected",
            ]
            is_network_error = any(err in error_str for err in network_errors)

            # Calculate delay with exponential backoff
            delay = min(base_delay * (2 ** min(retries - 1, 6)), 300)  # Max 5 minutes

            if is_network_error:
                logger.warning(
                    f"Network error: {error_type}: {e}. "
                    f"Restarting in {delay:.0f}s... ({retries}/{max_retries})"
                )
            else:
                # Critical/unexpected error - log full traceback
                logger.error(
                    f"CRITICAL ERROR - Bot crashed!\n"
                    f"Error type: {error_type}\n"
                    f"Message: {e}\n"
                    f"Traceback:\n{traceback.format_exc()}\n"
                    f"Restarting in {delay:.0f}s... ({retries}/{max_retries})"
                )
                
                # Track fast consecutive failures (might indicate a code bug)
                consecutive_fast_failures += 1
                if consecutive_fast_failures >= 5:
                    logger.critical(
                        "5 consecutive fast failures detected! "
                        "This might indicate a code bug. Increasing delay."
                    )
                    delay = 60  # 1 minute cooldown

            await asyncio.sleep(delay)

    if retries >= max_retries:
        print(f"Max retries ({max_retries}) exceeded. Bot is shutting down.")
        print("Check logs for error details.")
        sys.exit(1)


if __name__ == "__main__":
    print("=" * 50)
    print("  Telegram AI Bot - Starting...")
    print("  Press Ctrl+C to stop")
    print("=" * 50)
    
    try:
        asyncio.run(run_with_retry())
    except KeyboardInterrupt:
        print("\n" + "=" * 50)
        print("  Bot stopped by user")
        print("=" * 50)
    except Exception as e:
        print(f"\nFATAL ERROR: {e}")
        traceback.print_exc()
        sys.exit(1)
