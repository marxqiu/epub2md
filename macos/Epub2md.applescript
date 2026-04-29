on run
	set chosenFiles to choose file with prompt "Choose EPUB file(s) to convert" with multiple selections allowed
	open chosenFiles
end run

on open droppedItems
	set convertedOutputs to {}
	set skippedCount to 0
	
	repeat with droppedItem in droppedItems
		set epubPath to POSIX path of droppedItem
		if epubPath ends with ".epub" or epubPath ends with ".EPUB" then
			set appPath to POSIX path of (path to me)
			set toolPath to appPath & "Contents/Resources/epub2md"
			set outputRoot to (POSIX path of (path to documents folder)) & "Book Markdown"
			set commandText to "EPUB_MD_NOTIFY=0 EPUB_MD_OUTPUT_ROOT=" & quoted form of outputRoot & " " & quoted form of toolPath & " " & quoted form of epubPath
			
			try
				set resultText to do shell script commandText
				set outputPath to paragraph -1 of resultText
				set end of convertedOutputs to outputPath
			on error errorMessage number errorNumber
				display dialog "EPUB conversion failed:" & return & return & errorMessage buttons {"OK"} default button "OK" with icon stop
				return
			end try
		else
			set skippedCount to skippedCount + 1
		end if
	end repeat
	
	if (count of convertedOutputs) is 0 then
		display dialog "No EPUB files were converted." buttons {"OK"} default button "OK" with icon caution
		return
	end if
	
	set firstOutput to item 1 of convertedOutputs
	do shell script "open " & quoted form of firstOutput
	
	set messageText to "Converted " & (count of convertedOutputs) & " EPUB file(s)."
	if skippedCount > 0 then
		set messageText to messageText & " Skipped " & skippedCount & " non-EPUB item(s)."
	end if
	display notification messageText with title "Epub2md"
end open
