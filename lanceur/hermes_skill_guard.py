"""Require a successful verdict for writes made by the native skill manager."""

PATCH_SOURCE = r'''
def _fred_install_skill_guard():
    import logging
    from tools import skill_manager_tool

    logger = logging.getLogger('kiara.hermes.skills')

    def checked_scan(directory):
        try:
            result = skill_manager_tool.scan_skill(directory, source='agent-created')
            allowed, reason = skill_manager_tool.should_allow_install(result)
            if allowed is True:
                return None
            report = skill_manager_tool.format_scan_report(result)
            return f'Security scan blocked this skill ({reason}):\n{report}'
        except Exception:
            logger.warning('Analyse de sécurité des skills Hermes indisponible.')
            return 'Analyse de sécurité indisponible. Modification de la skill refusée.'

    # Hermes restores the original file when its post-write check returns an error.
    skill_manager_tool._security_scan_skill = checked_scan
'''
