-- App de arrastar: solte um .gcode no icone, ou abra o app e escolha o arquivo.
-- Roda ~/.claude/skills/modelagem/scripts/imprimir_gcode.py (aquece mesa 60 / bico 220) no Terminal (mostra o progresso; Ctrl-C desliga bico e mesa).
property py_na_casa : ".venvs/seguidor/bin/python"
property script_na_casa : ".claude/skills/modelagem/scripts/imprimir_gcode.py"

on run
	set escolhido to choose file with prompt "Escolha o arquivo .gcode para imprimir" of type {"gcode", "gco", "gc", "txt"}
	imprimir(POSIX path of escolhido)
end run

on open arquivos
	imprimir(POSIX path of (item 1 of arquivos))
end open

on imprimir(caminho)
	set nome to do shell script "basename " & quoted form of caminho
	display dialog "Imprimir " & nome & "?" & return & return & "Vai aquecer a mesa (60) e o bico (220) e mover a impressora. Confira filamento e mesa limpa." buttons {"Cancelar", "Imprimir"} default button "Cancelar" with icon caution
	set casa to POSIX path of (path to home folder)
	set cmd to "caffeinate -i " & quoted form of (casa & py_na_casa) & " -u " & quoted form of (casa & script_na_casa) & " " & quoted form of caminho
	tell application "Terminal"
		activate
		do script cmd
	end tell
end imprimir


