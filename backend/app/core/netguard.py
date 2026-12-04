"""URL safety and network guard utilities."""

from __future__ import annotations

from urllib.parse import urlparse


def check_url(url: str) -> bool:
    """
    Check if a URL is safe to fetch.
    
    This is a placeholder implementation. In production, this would:
    - Block private IP ranges (RFC 1918)
    - Block localhost
    - Block metadata endpoints (e.g., AWS metadata service)
    - Enforce allowlists/blocklists
    """
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        
        # Basic safety checks
        hostname = parsed.hostname or ""
        if hostname in ("localhost", "127.0.0.1", "::1"):
            return False
        
        # Block common metadata endpoints
        if hostname in ("169.254.169.254", "[fd00:ec2::254]"):
            return False
            
        return True
    except Exception:
        return False


def is_private_ip(hostname: str) -> bool:
    """Check if hostname resolves to a private IP."""
    # Simplified - in production would do DNS resolution
    private_prefixes = ("10.", "192.168.", "172.16.", "172.17.", "172.18.", 
                        "172.19.", "172.20.", "172.21.", "172.22.", "172.23.",
                        "172.24.", "172.25.", "172.26.", "172.27.", "172.28.",
                        "172.29.", "172.30.", "172.31.")
    return hostname.startswith(private_prefixes)