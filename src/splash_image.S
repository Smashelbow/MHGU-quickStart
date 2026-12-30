.arm
.section .data.splash_image,"aw",%progbits
.balign 512
.global splash_image_pixels
splash_image_pixels:
.incbin "splash_640x360.rgba"
.global splash_image_pixels_end
splash_image_pixels_end:

.section .note.GNU-stack,"",%progbits
